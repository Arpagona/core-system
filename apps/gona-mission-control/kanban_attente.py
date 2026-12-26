"""Une carte Kanban attend-elle précisément une réponse de Thibaud ? Lecture seule, bibliothèque standard.

Utilisé par `qcm.py` (décision, base ouverte en lecture seule) et par `qcm_reprise_triage.py` (revérification juste avant
l'écriture). Une seule définition : ce qui est reprenable est ce que ce module reconnaît, rien d'autre.

Deux cas reprenables, et deux seulement :
  - `blocked` + `block_kind=needs_input`, dernier événement d'état = `blocked` de type needs_input, aucun worker actif ;
  - `triage` dû à `block_loop_detected` de type needs_input (le disjoncteur du noyau Hermes a classé la carte après deux
    attentes successives de même nature), sans aucun événement d'état ensuite.
Tout le reste (pause manuelle, arrêt demandé, planifiée, `capability`, `transient`, `gave_up`, triage créé ou posé à la main,
carte sans responsable, carte en cours, terminée, archivée) n'est jamais repris.
"""
import json
import sqlite3

# Événements sans effet sur l'état de la carte : ils peuvent suivre le blocage sans l'invalider.
BENIGN = ('commented', 'heartbeat', 'worker_result', 'attached', 'terminal_worker_reaped', 'workspace_cleanup_deferred_shared')


def _payload(raw):
    try:
        p = json.loads(raw or '{}')
    except (TypeError, ValueError):
        return {}
    return p if isinstance(p, dict) else {}


def diagnostic(conn, card):
    """{'mode': 'blocked'|'triage'|None, 'event': id de l'événement d'attente ou None, 'status': …, 'why': texte}."""
    conn.row_factory = sqlite3.Row
    t = conn.execute('select status, assignee, block_kind, worker_pid from tasks where id=?', (card,)).fetchone()
    if t is None:
        return {'mode': None, 'event': None, 'status': None, 'why': 'carte introuvable'}
    status = t['status']
    out = lambda why: {'mode': None, 'event': None, 'status': status, 'why': why}
    if status not in ('blocked', 'triage'):
        return out('la carte n’attend pas (statut %s)' % status)
    if not (t['assignee'] or '').strip():
        return out('carte sans responsable : jamais relancée automatiquement')
    if t['block_kind'] != 'needs_input':
        return out('pause ou sécurité (%s) : non reprise' % (t['block_kind'] or 'sans type'))
    marks = ','.join('?' * len(BENIGN))
    last = conn.execute('select id, kind, payload from task_events where task_id=? and kind not in (%s) order by id desc limit 1' % marks,
                        (card, *BENIGN)).fetchone()
    p = _payload(last['payload']) if last else {}
    if status == 'blocked':
        if t['worker_pid']:
            return out('un worker est encore actif')
        if not last or last['kind'] != 'blocked' or p.get('kind') != 'needs_input':
            return out('le blocage ne vient pas d’une attente de réponse')
        return {'mode': 'blocked', 'event': last['id'], 'status': status, 'why': ''}
    if not last or last['kind'] != 'block_loop_detected' or p.get('kind') != 'needs_input':
        return out('triage sans boucle needs_input : non repris')
    return {'mode': 'triage', 'event': last['id'], 'status': status, 'why': ''}


def diagnostic_geste(conn, card):
    """Geste de Thibaud en attente sur une carte bloquée `capability` (lot « geste »), ou mode None.

    Seul ce chemin accepte de reprendre une carte bloquée `capability` : carte `blocked` + `block_kind=capability`,
    dernier événement d'état = ce blocage, aucun worker actif, responsable présent. Tout le reste (pause, arrêt humain,
    verrou de sécurité, `transient`, `needs_input`, triage, carte en cours ou terminée) n'est jamais repris ici.
    """
    conn.row_factory = sqlite3.Row
    t = conn.execute('select status, assignee, block_kind, worker_pid from tasks where id=?', (card,)).fetchone()
    if t is None:
        return {'mode': None, 'event': None, 'status': None, 'why': 'carte introuvable'}
    status = t['status']
    out = lambda why: {'mode': None, 'event': None, 'status': status, 'why': why}
    if status != 'blocked':
        return out('la carte n’attend pas (statut %s)' % status)
    if not (t['assignee'] or '').strip():
        return out('carte sans responsable : jamais relancée automatiquement')
    if t['block_kind'] != 'capability':
        return out('blocage %s : pas un geste en attente' % (t['block_kind'] or 'sans type'))
    if t['worker_pid']:
        return out('un worker est encore actif')
    marks = ','.join('?' * len(BENIGN))
    last = conn.execute('select id, kind, payload from task_events where task_id=? and kind not in (%s) order by id desc limit 1' % marks,
                        (card, *BENIGN)).fetchone()
    p = _payload(last['payload']) if last else {}
    if not last or last['kind'] != 'blocked' or p.get('kind') != 'capability':
        return out('le blocage ne vient pas d’un geste en attente')
    return {'mode': 'capability', 'event': last['id'], 'status': status, 'why': ''}
