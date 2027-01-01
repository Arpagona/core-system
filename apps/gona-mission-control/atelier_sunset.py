"""Projection Sunset, GET uniquement. Aucune commande, trace libre ou URL de livrable."""
import hashlib
import json
import os
import re
import time
from collections import defaultdict, deque

import atelier_projection as ap
from atelier_reel import TRAVAIL_VERS
from atelier_terminal import expurger
from task_progress import normalize_plan


def texte(value):
    clean = expurger(value, 240)
    clean = re.sub(r'\S+@\S+|(?:^|\s)(?:/|~|[A-Za-z]:\\)\S+|\S+://\S+', ' [masqué]', clean)
    return ap.expurger(clean, 180)


def seuil():
    try:
        seconds = int(os.environ.get('ATELIER_SIGNAL_S', ap.SEUIL_ACTIVITE_S))
        if 1 <= seconds <= 3600:
            return seconds
    except ValueError:
        pass
    return ap.SEUIL_ACTIVITE_S


def plan(payload):
    try:
        note = json.loads(payload or '{}')['note']
        return normalize_plan(json.loads(note.split('MC_PLAN_V1', 1)[1].strip()))
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        return None


def reel(registre, now, tenant=None, responsable=None):
    """Joindre exécution, plan, chronologie et clôture dans la transaction du Kanban."""
    details = {}
    ttl = seuil()

    def lire(con, tasks, runs):
        # Sur une carte close, seul completed peut désigner la tentative qui a livré.
        closes = {}
        for e in con.execute("select task_id,run_id,id,created_at from task_events "
                             "where kind='completed' order by created_at,id"):
            closes[e['task_id']] = e
        tries = {}
        for task in tasks:
            tid = task['id']
            if task['status'] == 'archived':
                continue
            end = closes.get(tid) if task['status'] == 'done' else None
            rid = end['run_id'] if end else task['current_run_id']
            run = runs.get(rid)
            if run and run['task_id'] == tid:
                tries[tid] = run
            details[tid] = dict(fin=ap._iso(task['completed_at']), cloture=end['id'] if end else None,
                                 journal=[], run=None, signal=None, debut=None, confirme=False)
        history = defaultdict(lambda: deque(maxlen=6))
        plans = {}
        work = set()
        for e in con.execute("""select id,task_id,run_id,kind,created_at,
                case when kind='heartbeat' and payload like '%MC_PLAN_V1%' then payload end as plan
                from task_events where run_id is not null and
                (kind!='heartbeat' or payload like '%MC_PLAN_V1%') order by created_at,id"""):
            tid = e['task_id']
            run = tries.get(tid)
            if not run or e['run_id'] != run['id'] or not e['created_at'] or e['created_at'] > now:
                continue
            if run['started_at'] and e['created_at'] < run['started_at']:
                continue
            name = TRAVAIL_VERS.get(e['kind'])
            if e['plan']:
                value = plan(e['plan'])
                if value:
                    plans[tid] = value
                    name = 'Plan mis à jour'
            if not name:
                continue
            if e['kind'] == 'worker_result' or tid in plans:
                work.add(tid)
            history[tid].append(dict(id=e['id'], at=ap._iso(e['created_at']), texte=name))
        # Ces références portent sur la carte. Pas de run_id dans task_comments.
        for r in con.execute("select task_id,id,created_at,body from task_comments "
                             "where body like 'MC_PROOF_V1 %' order by created_at,id"):
            tid = r['task_id']
            if tid not in details:
                continue
            try:
                proof = json.loads(r['body'].split(' ', 1)[1].splitlines()[0])
            except (ValueError, IndexError):
                continue
            if not isinstance(proof, dict) or not isinstance(proof.get('refs'), list) or not proof['refs']:
                continue
            step = proof.get('step')
            details[tid]['preuve'] = dict(id=r['id'], at=ap._iso(r['created_at']),
                                          etape=step if type(step) is int and step > 0 else None)
        for tid, run in tries.items():
            beat = run['last_heartbeat_at']
            fresh = beat and 0 <= now-beat <= ttl and beat >= (run['started_at'] or 0)
            active = (fresh and run['status'] == 'running' and not run['ended_at']
                      and tid in work and ap._pid_vivant(run['worker_pid']))
            d = details[tid]
            d.update(run=run['id'], agent=texte(run['profile']), debut=ap._iso(run['started_at']),
                     signal=ap._iso(beat), confirme=bool(active), journal=list(history[tid]))
            if tid in plans:
                p = plans[tid]
                d.update(faites=sum(step['done'] for step in p['steps']), total=len(p['steps']),
                         unite='étapes du plan', suite=texte(p['next']),
                         objectif=texte(p['steps'][-1]['label']),
                         etapes=[texte(step['label']) for step in p['steps'] if step['done']])

    # Ne pas remettre en cache la fraîcheur d'un signal sous une génération de pagination.
    cards, cursor, _ = registre._lire(now, complement=lire)
    visible = ap._filtrer(list(cards.values()), tenant, responsable)
    closed = sorted((c for c in visible if c['zone'] == 'termine'),
                    key=lambda c: (c['_completed_at'], c['id']), reverse=True)
    opened = [c for c in visible if c['raw']['status'] not in ('archived', 'done')]
    items = []
    for c in opened + closed[:3]:
        d = details[c['id']]
        status = c['raw']['status']
        if status != 'running' or c['zone'] != 'production':
            d.update(confirme=False, suite='', objectif='')
        if not d.get('agent'):
            d['agent'] = texte(c['agent']['profil'])
        # Un résultat réel reste une référence Kanban. Jamais de texte libre de tasks.result.
        d.update(key=c['key'], titre=texte(c['titre']), zone=c['zone'], statut=status,
                 modele=texte(c['agent']['modele_libelle']), defaut=c['agent']['modele_source'] == 'defaut',
                 resultat=c['resultat']['present'],
                 bloque=status == 'blocked', motif=texte(c['qualifier']) if status != 'running' else '',
                 preuves=c['preuves'], reprise=c['echeance'])
        items.append(d)
    return dict(ok=True, monde='reel', board=registre.board, curseur=cursor, temps=ap._iso(now),
                seuil=ttl, taches=items, closes=len(closed))


def demo(now):
    """Scénario local déterministe. Aucun accès aux bases ou aux processus."""
    t = dict(key='demo/charente', titre='Qualifier les entreprises de Charente', agent='Prospection',
             modele='DeepSeek', zone='production', statut='running', run=1, confirme=True,
             signal=ap._iso(now-4), debut=ap._iso(now-805), faites=14, total=21, unite='fiches examinées',
             suite='Vérifier les 7 fiches restantes', resultat=True,
             extrait='3 profils retenus · Fiches 02, 08 et 14',
             journal=[dict(id=14, at=ap._iso(now-4), texte='Fiche entreprise enregistrée')])
    return dict(ok=True, monde='demo', board='demo', temps=ap._iso(now), curseur=14, seuil=180,
                taches=[t], closes=0)


def instantane(banc, monde, board, user, tenant=None, responsable=None):
    now = time.time()
    if monde == 'demo':
        return demo(now)
    if monde != 'reel' or not banc.mode_reel:
        raise ap.AtelierError('Monde indisponible')
    snap = reel(banc.registre(board), now, tenant, responsable)
    snap['lecteur'] = hashlib.sha256(user.encode()).hexdigest()[:20] if user else None
    return snap
