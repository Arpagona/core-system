"""Projection Sunset, GET uniquement. Aucune commande, trace libre ou URL de livrable."""
import hashlib
import json
import os
import re
import time
from collections import defaultdict, deque

import atelier_projection as ap
import atelier_modeles as modeles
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


def categorie(c):
    if c['raw']['status'] != 'blocked':
        return None
    if c['zone'] == 'atoi':
        return 'decision'
    q = c['qualifier']
    if q in ('arrêt humain', 'verrou de sécurité'):
        return 'arret'
    if q == 'échec':
        return 'echec'
    if q.startswith('raison technique'):
        return 'technique'
    return 'autre'


def technique(r):
    """Sous-ensemble sans URL, processus, chemin, ni état déduit du silence."""
    m = (r.get('inference') or {}).get('modele')
    delta = time.time() - (r.get('epoch') or 0)
    return dict(ok=True, disponible=bool(r.get('disponible')), at=r.get('releve_at'),
                age=max(r.get('age_s') or 0, delta) if delta >= 0 else -1,
                temperature=(r.get('temperature') or {}).get('courante_c'),
                ventilateur=(r.get('ventilateur') or {}).get('rpm'),
                charge=(r.get('activite') or {}).get('gpu_pct'),
                utilisee=(r.get('vram') or {}).get('utilisee_mib'),
                capacite=(r.get('vram') or {}).get('totale_mib'),
                modele=texte(modeles.libelle(m)) if isinstance(m, str) and re.fullmatch(r'[\w.-]+', m) else None)


def outil(payload):
    try:
        name = json.loads(payload or '{}').get('tool')
        return {'read_file': 'document', 'write_file': 'document', 'search': 'loupe',
                'web_search': 'loupe', 'terminal': 'terminal'}.get(name)
    except (ValueError, TypeError, AttributeError):
        return None


# Aucun champ de texte libre des événements (sortie, commande, erreur, chemin)
# ne devient une ligne du journal. Les valeurs scalaires sont bornées.
INCIDENTS = {
    'crashed': 'Erreur · exécution interrompue', 'gave_up': 'Erreur · tentatives épuisées',
    'worker_lost': 'Erreur · liaison worker perdue', 'timed_out': 'Erreur · délai dépassé',
    'rate_limited': 'Erreur · limite de requêtes', 'tool_error': 'Erreur d’outil',
    'completion_blocked_plan': 'Clôture refusée · plan incomplet',
    'block_loop_detected': 'Blocage répété', 'dependency_wait': 'Attente de dépendance',
    'changes_requested': 'Corrections demandées', 'attached': 'Pièce jointe ajoutée',
}


def trace(kind, payload, detail):
    try:
        data = json.loads(payload) if payload else {}
    except (ValueError, TypeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    label = INCIDENTS.get(kind) or TRAVAIL_VERS.get(kind)
    if kind == 'tool_call':
        icon = outil(payload)
        if icon:
            detail['outil'] = icon
            return 'Outil · ' + icon
        return 'Appel d’outil · type non publié'
    if kind == 'file_changed':
        # Même le nom de base peut identifier une personne ou contenir un secret.
        suffix = str(data.get('path', '')).rpartition('.')[2].lower()
        return 'Fichier modifié' + (' · .' + suffix if suffix in (
            'py', 'js', 'mjs', 'html', 'css', 'md', 'json', 'csv', 'pdf', 'png') else '')
    if kind == 'worker_result':
        model = data.get('model')
        if isinstance(model, str) and model in modeles.LIBELLES:
            detail['modele_observe'] = modeles.nom_worker(model)
        output = data.get('last_output')
        if output:
            label += ' · sortie privée'
            # Extraire uniquement les quantités d'un bilan unittest complet.
            if isinstance(output, str):
                summary = re.search(r'(?m)^Ran ([0-9]{1,6}) tests? in [0-9.]+s\s+'
                                    r'(OK|FAILED)(?: \([^)\n]{1,90}\))?\s*$', output[-1000:])
                if summary:
                    label += ' · ' + summary[1] + ' tests · ' + ('succès' if summary[2] == 'OK' else 'échec')
    if kind in ('worker_result', 'rate_limited', 'tool_result'):
        label = label or 'Sortie d’outil'
        code = data.get('exit_code')
        if type(code) is int and -255 <= code <= 255:
            label += (' · erreur' if code else '') + ' · code ' + str(code)
    if kind in ('completed', 'worker_result', 'tool_result'):
        files = data.get('modified_files')
        if isinstance(files, list) and files:
            label += ' · fichiers modifiés (noms masqués) · ' + str(len(files))
    return label


def annonces(raw):
    try:
        refs = json.loads(raw or '{}').get('artifacts')
    except (ValueError, AttributeError):
        return
    if isinstance(refs, list):
        for ref in refs:
            if isinstance(ref, str) and ref.startswith(('/', 'reports/', 'MEDIA:')):
                yield ref.removeprefix('MEDIA:').strip()


def reel(registre, now, tenant=None, responsable=None, verifier=None, fichiers=None):
    """Joindre exécution, plan, chronologie et clôture dans la transaction du Kanban."""
    details = {}
    ttl = seuil()
    chemins = {}

    def lire(con, tasks, runs):
        # Sur une carte close, seul completed peut désigner la tentative qui a livré.
        closes = {}
        for e in con.execute("select task_id,run_id,id,created_at,payload from task_events "
                             "where kind='completed' order by created_at,id"):
            closes[e['task_id']] = e
        # Les 60 lignes par tentative ne sont utiles que pour les cartes de la fenêtre.
        # Même ordre et mêmes filtres que la projection. Une clôture exige completed.
        scoped = [t for t in tasks if (not tenant or t['tenant'] == tenant)
                  and (not responsable or t['assignee'] == responsable)]
        closed = sorted((t for t in scoped if t['status'] == 'done' and t['id'] in closes),
                        key=lambda t: (float(t['completed_at'] or 0), t['id']), reverse=True)
        scope = [t for t in scoped if t['status'] not in ('done', 'archived')] + closed[:3]
        attachments = defaultdict(list)
        if con.execute("select 1 from sqlite_master where type='table' and name='task_attachments'").fetchone():
            for row in con.execute('select task_id,stored_path from task_attachments order by id'):
                attachments[row[0]].append(row[1])
        # Seule une tentative terminée peut servir de référence historique sur un blocage.
        last = {}
        for r in runs.values():
            if r['ended_at'] and r['ended_at'] <= now:
                key = r['task_id']
                last[key] = max(last.get(key, (0, 0)), (r['ended_at'], r['id']))
        tries = {}
        for task in scope:
            tid = task['id']
            end = closes.get(tid) if task['status'] == 'done' else None
            rid = end['run_id'] if end else task['current_run_id']
            if not rid and task['status'] == 'blocked' and tid in last:
                rid = last[tid][1]
            run = runs.get(rid)
            if run and run['task_id'] == tid:
                tries[tid] = run
            details[tid] = dict(fin=ap._iso(task['completed_at']), cloture=end['id'] if end else None,
                                 journal=[], run=None, signal=None, debut=None, confirme=False)
            if end:
                chemins[tid] = list(dict.fromkeys(attachments[tid] + list(annonces(end['payload']))))
        history = defaultdict(lambda: deque(maxlen=60))
        plans = {}
        work = set()
        # Requête indexée en lots pour ne pas dépasser la limite de paramètres SQLite.
        def events():
            ids = [r['id'] for r in tries.values()]
            for offset in range(0, len(ids), 400):
                batch = ids[offset:offset+400]
                marks = ','.join('?' for _ in batch)
                yield from con.execute(f"""select id,task_id,run_id,kind,created_at,
                case when kind='heartbeat' and payload like '%MC_PLAN_V1%' then payload end as plan,
                case when kind in ('tool_call','tool_result','rate_limited','file_changed','completed',
                                  'worker_result') then payload end as trace
                from task_events where run_id in ({marks}) and
                (kind!='heartbeat' or payload like '%MC_PLAN_V1%') order by created_at,id""", batch)

        for e in events():
            tid = e['task_id']
            run = tries.get(tid)
            if not run or e['run_id'] != run['id'] or not e['created_at'] or e['created_at'] > now:
                continue
            if run['started_at'] and e['created_at'] < run['started_at']:
                continue
            name = trace(e['kind'], e['trace'], details[tid])
            info = None
            if e['plan']:
                value = plan(e['plan'])
                if value:
                    plans[tid] = value
                    name = 'Plan mis à jour'
                    info = '%d / %d étapes' % (sum(step['done'] for step in value['steps']), len(value['steps']))
            if not name:
                continue
            if e['kind'] in ('worker_result', 'tool_call') or tid in plans:
                work.add(tid)
            history[tid].append(dict(id=e['id'], at=ap._iso(e['created_at']), texte=name, info=info))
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
            d.update(run=run['id'], fin_run=ap._iso(run['ended_at']), debut=ap._iso(run['started_at']),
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
        d['agent'] = ''
        if c['agent']['profil'] or d['run'] or status == 'running':
            d['agent'] = d.get('modele_observe') or texte(modeles.nom_worker(c['agent']['modele_effectif']))
        d['pieces'] = []
        for raw in chemins.get(c['id'], []):
            ref = hashlib.sha256(json.dumps([c['key'], d['cloture'], raw]).encode()).hexdigest()
            try:
                fichier = verifier(raw) if verifier else None
            except (ValueError, OSError, RuntimeError):
                fichier = None
            d['pieces'].append(ref if fichier else None)
            if fichier and fichiers is not None:
                fichiers[ref] = fichier
        creator = c['scope']['cree_par']
        origine = 'GONA' if str(creator).lower() == 'gona' else 'Kanban · ' + registre.board.upper()
        d.update(arrivee=c['raw']['created_at'], origine=origine, priorite=c['priorite'],
                 categorie=categorie(c), dependances=c['dependances_ouvertes'])
        # Un résultat réel reste une référence Kanban. Jamais de texte libre de tasks.result.
        d.update(key=c['key'], titre=texte(c['titre']), zone=c['zone'], statut=status,
                 modele=texte(c['agent']['modele_libelle']), defaut=c['agent']['modele_source'] == 'defaut',
                 resultat=c['resultat']['present'] or any(d['pieces']), texte_present=c['resultat']['present'],
                 bloque=status == 'blocked', motif=texte(c['qualifier']) if status != 'running' else '',
                 preuves=c['preuves'], reprise=c['echeance'])
        items.append(d)
    return dict(ok=True, monde='reel', board=registre.board, curseur=cursor, temps=ap._iso(now),
                seuil=ttl, taches=items, closes=len(closed))


def demo(now):
    """Scénario local déterministe. Aucun accès aux bases ou aux processus."""
    t = dict(key='demo/charente', titre='Qualifier les entreprises de Charente', agent=modeles.nom_worker('deepseek-v4.1-flash'), outil='document',
             modele=modeles.libelle('deepseek-v4.1-flash'), zone='production', statut='running', run=1, confirme=True,
             signal=ap._iso(now-4), debut=ap._iso(now-805), faites=14, total=21, unite='fiches examinées',
             suite='Vérifier les 7 fiches restantes', resultat=True,
             extrait='3 profils retenus · Fiches 02, 08 et 14',
             journal=[dict(id=14, at=ap._iso(now-4), texte='Fiche entreprise enregistrée')])
    return dict(ok=True, monde='demo', board='demo', temps=ap._iso(now), curseur=14, seuil=180,
                taches=[t, dict(key='demo/avis', titre='Valider le brouillon de présentation',
                      zone='atoi', statut='blocked', bloque=True, categorie='decision',
                      motif='Choisir la version courte ou longue. Aucun envoi.', journal=[])], closes=0)


def instantane(banc, monde, board, user, tenant=None, responsable=None, verifier=None, fichiers=None):
    now = time.time()
    if monde == 'demo':
        return demo(now)
    if monde != 'reel' or not banc.mode_reel:
        raise ap.AtelierError('Monde indisponible')
    snap = reel(banc.registre(board), now, tenant, responsable, verifier, fichiers)
    snap['lecteur'] = hashlib.sha256(user.encode()).hexdigest()[:20] if user else None
    return snap
