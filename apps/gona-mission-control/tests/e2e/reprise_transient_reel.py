#!/usr/bin/env python3
"""Banc réel de la reprise d'une carte arrêtée par son budget : vrai noyau Kanban d'Hermes (kanban_db), vraie CLI
`hermes kanban`, base JETABLE. Données synthétiques ; aucune carte réelle.

Vérifie : budget épuisé → la carte repart (commentaire de point de reprise + unblock natif) ; arrêt humain et arrêt de
sécurité ne repartent jamais ; deux reprises au plus, puis alerte sans nouvelle reprise ; sortie de triage réelle.
À lancer avec le Python du venv Hermes :
    ~/.openclaw/workspace/hermes-agent/venv/bin/python tests/e2e/reprise_transient_reel.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(HERE))
tmp = Path(tempfile.mkdtemp(prefix='reprise-transient-'))
DB = tmp / 'kanban.db'
os.environ.update(HERMES_KANBAN_DB=str(DB), HERMES_KANBAN_BOARD='gona', GONA_MC_TOKEN_FILE=str(tmp / 'tok'))
(tmp / 'tok').write_text('x')
os.environ.pop('HERMES_DELEGATED_CHILD_CONTEXT', None)
os.environ['GONA_QCM_DIR'] = str(tmp / 'qcm')
os.environ['GONA_REPRISE_LOG'] = str(tmp / 'reprise.jsonl')
from hermes_cli import kanban_db as kb   # noqa: E402
from hermes_cli import kanban_db_connect as kbc   # noqa: E402
import atoi, config, qcm   # noqa: E402
import reprise_transient as rt   # noqa: E402

qcm.QCM_DIR = tmp / 'qcm'; (qcm.QCM_DIR / 'sets').mkdir(parents=True)
qcm.DECISIONS = tmp / 'decisions.jsonl'
atoi.db_path = lambda board: DB
BUDGET = ("Budget de tour épuisé en pleine mise en œuvre : code corrigé, tests verts. Reste : PR + CI + clôture. "
          "Rien publié, rien poussé ni fusionné.")


def cli_reelle(*args):
    """Vraie CLI `hermes kanban`, épinglée sur la base jetable (`--board` retiré : il l'emporterait sur l'épingle)."""
    import subprocess
    a = list(args)
    if a[:1] == ['--board']:
        a = a[2:]
    env = {k: v for k, v in os.environ.items()
           if k not in ('HERMES_KANBAN_TASK', 'HERMES_KANBAN_WORKSPACE', 'HERMES_DELEGATED_CHILD_CONTEXT')}
    r = subprocess.run([config.HERMES_CLI, '-p', config.PROFILE_NAME, 'kanban', *a], capture_output=True, text=True,
                       timeout=60, env=env)
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout)[-200:])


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


def commentaires(t, auteur=None):
    q = 'select author, body from task_comments where task_id=?'
    return [tuple(r) for r in conn.execute(q + (' and author=?' if auteur else '') + ' order by id',
                                           ((t, auteur) if auteur else (t,)))]


def bloque_budget(t, reason=BUDGET):
    """Le worker s'arrête sur son budget : blocage transient, comme le font les vrais workers."""
    kb.block_task(conn, t, reason=reason, kind='transient')


def neuf(titre):
    t = kb.create_task(conn, title=titre, assignee='gpt5', tenant='arpagona')
    conn.execute("update tasks set status='ready' where id=?", (t,)); conn.commit()
    kb.claim_task(conn, t)
    return t


try:
    # 1) budget épuisé : la carte repart, avec son dernier commentaire
    A = neuf('Carte A (budget épuisé)')
    kb.add_comment(conn, A, 'gpt5', 'Point de reprise : reste la PR et la clôture (commentaire 887).')
    bloque_budget(A)
    check(statut(A) == 'blocked', 'A : bloquée transient, comme après un budget épuisé')
    r = rt.passer(boards=('gona',), cli=cli_reelle)
    check(statut(A) == 'ready', 'A : budget épuisé → la carte repart (ready)')
    check('unblocked' in kinds(A), 'A : transition native unblocked')
    com = commentaires(A, 'gona-reprise')
    check(len(com) == 1 and 'Reprise automatique 1/2' in com[0][1] and 'commentaire 887' in com[0][1],
          'A : commentaire de reprise avec le dernier commentaire (point de reprise)')
    check(len(r['reprises']) == 1 and rt._lire_etat()['cartes'][A]['n'] == 1, 'A : état local n=1')
    r = rt.passer(boards=('gona',), cli=cli_reelle)
    check(r['reprises'] == [] and len(commentaires(A, 'gona-reprise')) == 1, 'A : rejouer la passe ne fait rien')

    # 2) arrêt humain : jamais
    B = neuf('Carte B (arrêt humain)')
    bloque_budget(B, reason="Arrêtée par Thibaud depuis le chat — budget de tour épuisé.")
    r = rt.passer(boards=('gona',), cli=cli_reelle)
    check(statut(B) == 'blocked' and not commentaires(B, 'gona-reprise'), 'B : arrêt humain → jamais relancée')

    # 3) arrêt de sécurité (registre Sovol) : jamais
    C = neuf('Carte C (sécurité)')
    bloque_budget(C)
    atoi.ajouter_verrou(C, 'Collision Z : machine hors service. Aucun mouvement.')
    r = rt.passer(boards=('gona',), cli=cli_reelle)
    check(statut(C) == 'blocked' and not commentaires(C, 'gona-reprise'), 'C : verrou de sécurité → jamais relancée')

    # 4) autre panne passagère (délai) : pas notre cas
    D = neuf('Carte D (délai)')
    bloque_budget(D, reason='Timeout du provider pendant la rédaction.')
    rt.passer(boards=('gona',), cli=cli_reelle)
    check(statut(D) == 'blocked' and not commentaires(D, 'gona-reprise'), 'D : pression hors budget → laissée telle quelle')

    # 5) deuxième reprise (le noyau route en triage) puis alerte
    kb.claim_task(conn, A)
    bloque_budget(A)   # recurrences = 2 → triage par le disjoncteur du noyau
    check(statut(A) == 'triage' and 'block_loop_detected' in kinds(A), 'A : deuxième arrêt budget → triage (noyau Hermes)')
    r = rt.passer(boards=('gona',), cli=cli_reelle)   # le triage passe par le venv Hermes (_triage réel)
    check(statut(A) == 'ready', 'A : deuxième reprise réelle depuis le triage (specify_triage_task) → ready')
    check(rt._lire_etat()['cartes'][A]['n'] == 2, 'A : état local n=2')
    kb.claim_task(conn, A)
    bloque_budget(A)
    check(statut(A) == 'triage', 'A : troisième arrêt budget → triage')
    r = rt.passer(boards=('gona',), cli=cli_reelle)
    check(r['reprises'] == [] and len(r['alertes']) == 1, 'A : deux reprises faites → alerte, aucune troisième reprise')
    check(statut(A) == 'triage', 'A : reste en triage (rien d’autre tenté)')
    txt = r.get('alertes_texte') or ['']
    check(txt and txt[0].startswith('Alerte :') and '?' not in txt[0], 'A : texte d’alerte sans question')
    r = rt.passer(boards=('gona',), cli=cli_reelle)
    check(r['alertes'] == [] and r['alertes_texte'] == [], 'A : l’alerte n’est dite qu’une fois')
    check(len(commentaires(A, 'gona-reprise')) == 3, 'A : 2 commentaires de reprise + 1 commentaire d’alerte')
    print('\nbase jetable :', DB)
    print('état :', json.dumps(rt._lire_etat(), ensure_ascii=False)[:400])
finally:
    conn.close()
print('\nRÉSULTAT :', 'OK' if not bad else 'ECHEC (%d)' % len(bad))
sys.exit(0 if not bad else 1)
