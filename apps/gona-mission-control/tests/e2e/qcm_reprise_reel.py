#!/usr/bin/env python3
"""Banc réel de la reprise QCM : vrai noyau Kanban d'Hermes (kanban_db), vraie CLI `hermes kanban`, base JETABLE.

Reproduit la régression (deux attentes needs_input → `block_loop_detected` → triage ; réponses commentées sans reprise),
puis vérifie la reprise sur deux lots successifs, les dépendances et les refus. Données synthétiques ; aucune carte réelle.
À lancer avec le Python du venv Hermes :   ~/.openclaw/workspace/hermes-agent/venv/bin/python tests/e2e/qcm_reprise_reel.py [--ancien]
`--ancien` neutralise la reprise (équivaut au code d'avant) pour montrer la régression.
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(HERE))
tmp = Path(tempfile.mkdtemp(prefix='qcm-reprise-'))
DB = tmp / 'kanban.db'
os.environ.update(HERMES_KANBAN_DB=str(DB), HERMES_KANBAN_BOARD='gona',
                  GONA_MC_TOKEN_FILE=str(tmp / 'tok'))
(tmp / 'tok').write_text('x')
os.environ.pop('HERMES_DELEGATED_CHILD_CONTEXT', None)
from hermes_cli import kanban_db as kb   # noqa: E402
from hermes_cli import kanban_db_connect as kbc   # noqa: E402
import config, qcm   # noqa: E402

ANCIEN = '--ancien' in sys.argv
qcm.QCM_DIR = tmp / 'qcm'; (qcm.QCM_DIR / 'sets').mkdir(parents=True)
qcm.DECISIONS = tmp / 'decisions.jsonl'
qcm._kanban_db = lambda board: DB


def cli_reelle(*args):
    """Vraie CLI `hermes kanban`, épinglée sur la base jetable (`--board` explicite l'emporterait sur l'épingle : retiré)."""
    import subprocess
    a = list(args)
    if a[:1] == ['--board']:
        a = a[2:]
    env = {k: v for k, v in os.environ.items() if k not in ('HERMES_KANBAN_TASK', 'HERMES_KANBAN_WORKSPACE', 'HERMES_DELEGATED_CHILD_CONTEXT')}
    r = subprocess.run([config.HERMES_CLI, '-p', config.PROFILE_NAME, 'kanban', *a], capture_output=True, text=True, timeout=60, env=env)
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout)[-200:])


qcm._cli = cli_reelle
conn = kbc.connect(DB)
bad = []


def check(cond, msg):
    print(('OK   ' if cond else 'ECHEC'), msg)
    if not cond:
        bad.append(msg)


def statut(t):
    return conn.execute('select status from tasks where id=?', (t,)).fetchone()[0]


def kinds(t):
    return [r[0] for r in conn.execute('select kind from task_events where task_id=? order by id', (t,))]


def lot(sid, card, n=2):
    d = {'id': sid, 'titre': 'Lot ' + sid, 'card': card, 'board': 'gona',
         'items': [{'id': 'q%d' % i, 'ordre': i, 'question': 'Q%d ?' % i, 'duree': '5 s',
                    'choices': [{'id': 'oui', 'label': 'Oui'}, {'id': 'non', 'label': 'Non'}]} for i in range(1, n + 1)]}
    (qcm.QCM_DIR / 'sets' / (sid + '.json')).write_text(json.dumps(d))


def repondre(sid, n):
    r = None
    for i in range(1, n + 1):
        r = qcm.answer(sid, 'q%d' % i, 'oui', run_hook=False, resume=not ANCIEN)
    return r


def boucle(t):
    """Deux attentes needs_input de suite, comme t_44f18b3d (runs 207 et 208) → triage."""
    kb.block_task(conn, t, reason='Question 1', kind='needs_input'); kb.unblock_task(conn, t)
    kb.block_task(conn, t, reason='Question 2', kind='needs_input')


try:
    A = kb.create_task(conn, title='Carte A (synthétique)', assignee='gpt5', tenant='arpagona')
    boucle(A)
    check(statut(A) == 'triage' and 'block_loop_detected' in kinds(A), 'régression reproduite : la carte est en triage par block_loop_detected')
    lot('lot-a1', A); lot('lot-a2', A, 3)
    r = repondre('lot-a1', 2)
    print('   reprise:', r['reprise'])
    if ANCIEN:
        check(statut(A) == 'triage', 'ancien code : réponses commentées mais carte toujours en triage (régression)')
    else:
        check(statut(A) == 'ready', 'lot 1 complet : la carte repart (ready)')
        check(kinds(A).count('specified') == 1 and kinds(A).count('promoted') + kinds(A).count('specified') >= 1, 'un seul « specified »')
        n_ev = len(kinds(A)); repondre('lot-a1', 2); qcm.reprendre('lot-a1')
        check(len(kinds(A)) == n_ev + 2 and kinds(A).count('specified') == 1, 'rejouer le dernier choix ne relance pas (seuls 2 commentaires ajoutés)')
        # 2e lot : la carte repart, bloque de nouveau (compteur resté au plafond → triage direct), nouveau lot
        kb.claim_task(conn, A); boucle_encore = kb.block_task(conn, A, reason='Question 3', kind='needs_input')
        check(statut(A) == 'triage', 'après reprise, une nouvelle attente retombe en triage (disjoncteur inchangé)')
        qcm.answer('lot-a2', 'q1', 'oui', run_hook=False); qcm.answer('lot-a2', 'q2', 'oui', run_hook=False)
        check(statut(A) == 'triage', 'lot 2 incomplet : pas de reprise anticipée')
        qcm.answer('lot-a2', 'q3', 'oui', run_hook=False)
        check(statut(A) == 'ready' and kinds(A).count('specified') == 2, 'lot 2 complet : reprise unique (2e « specified »)')
        check(json.loads((qcm.QCM_DIR / 'resume-lot-a2.json').read_text())['etat'] == 'faite', 'état « faite » lisible côté interface')

        # dépendance non terminée : la carte repart seulement en todo
        P = kb.create_task(conn, title='Parent ouvert', assignee='gpt5', tenant='arpagona')
        B = kb.create_task(conn, title='Carte B (dépendance)', assignee='gpt5', tenant='arpagona', parents=[P])
        conn.execute("update tasks set status='ready' where id=?", (B,)); conn.commit()
        boucle(B); lot('lot-b', B)
        repondre('lot-b', 2)
        check(statut(B) == 'todo', 'dépendance ouverte : la carte attend ses parents (todo), jamais ready')

        # carte bloquée needs_input simple : unblock via la vraie CLI
        C = kb.create_task(conn, title='Carte C (blocage simple)', assignee='gpt5', tenant='arpagona')
        kb.block_task(conn, C, reason='Question', kind='needs_input'); lot('lot-c', C)
        repondre('lot-c', 2)
        check(statut(C) == 'ready' and kinds(C).count('unblocked') == 1, 'carte bloquée : reprise par la CLI, un seul « unblocked »')

        # pause manuelle / autre sécurité / autre triage / sans responsable : jamais repris
        D = kb.create_task(conn, title='Carte D (pause)', assignee='gpt5', tenant='arpagona')
        kb.block_task(conn, D, reason='Arrêtée par Thibaud depuis le chat', kind='capability'); lot('lot-d', D)
        repondre('lot-d', 2); check(statut(D) == 'blocked', 'arrêt demandé (capability) : non repris')
        E = kb.create_task(conn, title='Carte E (triage manuel)', assignee='gpt5', tenant='arpagona', triage=True); lot('lot-e', E)
        repondre('lot-e', 2); check(statut(E) == 'triage', 'triage posé à la main : non repris')
        F = kb.create_task(conn, title='Carte F (sans responsable)', tenant='arpagona')
        kb.block_task(conn, F, reason='Question', kind='needs_input'); lot('lot-f', F)
        repondre('lot-f', 2); check(statut(F) == 'blocked', 'carte sans responsable : non reprise')
        G = kb.create_task(conn, title='Carte G (planifiée)', assignee='gpt5', tenant='arpagona')
        kb.block_task(conn, G, reason='Question', kind='needs_input'); lot('lot-g', G)
        kb.unblock_task(conn, G)
        repondre('lot-g', 2); check(statut(G) == 'ready' and kinds(G).count('unblocked') == 1, 'carte déjà reprise : aucun doublon')
finally:
    conn.close(); shutil.rmtree(tmp, ignore_errors=True)
print('RESULTAT :', 'ECHEC ' + str(bad) if bad else 'tout est conforme')
sys.exit(1 if bad and not ANCIEN else 0)
