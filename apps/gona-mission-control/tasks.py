"""Tâches de fond lancées depuis le chat (« fil vivant » T2).

Modèle repris de Nod : le chat est le coordinateur. Un travail long devient une carte Kanban
(board gona, tenant arpagona) liée au message d'origine. La carte reste le registre unique :
l'état affiché (pastille, ligne « N en cours · M décisions dans À toi », fiche) est TOUJOURS relu dans le Kanban,
jamais copié. « Décision dans À toi » n'est affiché que si une décision RÉELLE est ouverte dans « À toi »
(`atoi.etat_carte`) ; sinon la carte est neutre, « en pause », avec sa raison. Seul le lien (carte ↔ message d'origine, étape de coût) est stocké dans chat.db,
donc les pastilles sont justes après un redémarrage.

Écritures vers Hermes : uniquement par la CLI `hermes kanban` (create, comment, unblock, reclaim, block).
Lectures : Kanban et state.db en lecture seule.
"""
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import time
from threading import RLock
from contextlib import closing
from pathlib import Path

import atoi
import kanban_attente
from datetime import datetime
from feed import _ro, failure_cause, one_line
from task_progress import normalize_plan
from worker_policy import WORKER_NAMES, choose, implicit_pair
from closure import closure as closure_of

BOARD = 'gona'
TENANT = 'arpagona'
ASSIGNEE = 'gpt5'

DEFAULT_THRESHOLD = 5.0       # dollars par tâche avant un point d'étape
OPEN_CAP = 8                  # tâches ouvertes lancées depuis le chat, au plus
ID_RE = re.compile(r't_[0-9a-f]{8,32}')
OPEN_STATES = ('running', 'waiting', 'blocked', 'queued', 'unconfirmed')
SIGNAL_MAX_AGE = 600     # 10 min sans aucun signe de vie (battement, événement, preuve) : « sans nouvelles », jamais « panne »
                         # (l'auto-battement du worker ne tombe qu'entre deux appels d'outil : un banc ou un build long est normal)
GROUP_S = float(os.environ.get('GONA_MC_GROUP_S') or 45)       # rafale de jalons : un seul message après ce calme
GROUP_MAX_S = float(os.environ.get('GONA_MC_GROUP_MAX_S') or 180)  # au-delà, on envoie quand même : le fil ne reste pas muet
TITLE_MAX = 60           # titre court d'un jalon (téléphone)
BULLETS_MAX = 4          # lignes d'une rafale : les constats (preuves) d'abord, le reste en dernier
PLAN_MARK = 'MC_PLAN_V1 '
PROOF_MARK = 'MC_PROOF_V1 '
MILESTONE_EVENTS = ('blocked', 'unblocked', 'scheduled', 'claimed', 'completed', 'completion_blocked_plan')
DONE_WINDOW = 86400      # cartes terminées visibles : celles des dernières 24 h (demande Thibaud 26/12/2026)
DONE_LIMIT = 12          # plafond des cartes terminées montrées (ordre : plus récente d'abord)

SCHEMA = """
create table if not exists bg_tasks(task text primary key, board text not null, conv text, origin text,
  title text, done_when text, created real, stopped integer not null default 0, cost_step integer not null default 0);
create index if not exists bg_origin on bg_tasks(origin);
create table if not exists bg_milestones(task text primary key, plan_sig text, steps_done text, next_seen text,
  proof_id integer not null default 0, event_id integer not null default 0, paused integer not null default 0,
  first_result integer not null default 0, pending text, pending_since real, updated real);
"""

LABELS = {'scheduled': 'reportée', 'running': 'en cours', 'waiting': 'attend ton geste', 'blocked': 'bloquée côté GONA', 'done': 'terminée',
          'failed': 'échec', 'stopped': 'arrêtée', 'queued': 'attend son tour', 'unconfirmed': 'sans nouvelles',
          'partial': 'clôture incomplète'}
# Qui doit agir, dit par l'état lui-même (la question, elle, vit uniquement dans « À toi »).
WHO = {'running': 'GONA', 'queued': 'GONA', 'blocked': 'GONA', 'unconfirmed': 'GONA', 'waiting': 'toi'}
STATE_ORDER = ('waiting', 'running', 'blocked', 'queued', 'unconfirmed', 'partial', 'failed', 'stopped', 'done')
TITLE_PREFIX_RE = re.compile(r'^\s*(?:GONA|ARPAGONA(?:\s+R&D)?|À\s*toi|Proposition accept[ée]e|D[ée]cision du compte rendu|Mission Control)\s*[—–-]\s*', re.I)
VERSION_TAIL_RE = re.compile(r'\s*\((?:version\s+)?[0-9a-f]{8,}\)\s*$', re.I)
PAREN_JARGON_RE = re.compile(r'\s*\([^()]*(?:[0-9a-f]{7,40}|/|PR\s*#?\d+|t_[0-9a-f]{6,}|\bPCI?D\b|\bCDP\b)[^()]*\)', re.I)
JARGON_RE = (
    (re.compile(r'\bPR\s*#?\d+', re.I), 'la mise en ligne'),
    (re.compile(r'\bPR\b'), 'mise en ligne'),      # « PR, CI verte, fusion » reste lisible au lieu de devenir « Verte, fusion »
    (re.compile(r'\bCI\b'), 'intégration'),
    (re.compile(r'\bcommit\s+[0-9a-f]{7,40}', re.I), 'la version en ligne'),
    (re.compile(r'\b[0-9a-f]{7,40}\b'), 'la version en ligne'),
    (re.compile(r'/(?:home|tmp|opt|srv|var|usr|etc)/\S+'), 'le fichier'),
    (re.compile(r'\b(?:kanban_complete|kanban_block|kanban_comment|kanban_heartbeat|MC_PROOF_V1|MC_PLAN_V1)\b'), 'la clôture'),
    (re.compile(r'\bt_[0-9a-f]{8,32}\b'), 'une autre carte'),
    (re.compile(r'\b(?:e2e|RPC|REST|JSON|SHA-?256|PID|WAL|HTTP)\b', re.I), ''),
)
# Causes fréquentes d'un blocage côté GONA, dites en français simple (motif brut → une phrase).
CAUSES = (
    (re.compile(r'garde de plan|preuve manquante|plan incomplet|proof_missing|plan_incomplete', re.I),
     'clôture refusée : une preuve manque, GONA la refait'),
    (re.compile(r'budget (?:de )?tours?|limite de tours|iterations|max.{0,12}turns|hors d[ée]lai|deadline', re.I),
     'budget de tours épuisé, GONA reprendra la suite'),
    (re.compile(r'session graphique|trousseau|GDM|[ée]cran de connexion|\bCDP\b', re.I),
     'session de l’ordinateur fermée, GONA attend qu’elle revienne'),
    (re.compile(r'offre (?:ferm[ée]e|retir[ée])|\b410\b', re.I), 'offre fermée, il n’y a plus rien à faire'),
    (re.compile(r'quota|plafond', re.I), 'plafond atteint, GONA attend la remise à zéro'),
    (re.compile(r'rien d[ée]pos[ée]|garde ok', re.I), 'geste non fait, GONA doit le refaire'),
)
STOPPED_BY_HUMAN_RE = re.compile(r'arr[êe]t[ée]e?s?\s+par\s+(?:Thibaud|toi)|arr[êe]t[ée]\s+depuis\s+le\s+chat', re.I)
# Suite d'un plan écrite AVANT une attente « À toi » (ex. « En attente de la réponse de Thibaud dans À toi : … »,
# « Demander la fenêtre GPU exclusive dans À toi », « Attendre la décision dans À toi pour … ») : jamais annoncée
# comme suite d'une carte reprise ni comme « Suite : » d'un jalon (incident Sunset 01/01/2027, t_fadbd0f9).
ATTENTE_SUITE_RE = re.compile(
    r"(?:dans\s+(?:l[’']onglet\s+)?à\s*toi\b|attente\s+(?:de|d[’'])|\battend(?:s|re|ant)?\s+"
    r"(?:ta\s+r[ée]ponse|la\s+(?:r[ée]ponse|d[ée]cision))|\br[ée]ponse\s+de\s+thibaud|\bd[ée]cision\s+de\s+thibaud)", re.I)


def readable_title(title, limit=90):
    """Titre lisible : sans préfixe machine (« GONA — », « À toi — ») ni empreinte de version, coupé sur un mot."""
    text = one_line(title, 300)
    for _ in range(3):
        stripped = TITLE_PREFIX_RE.sub('', text)
        if stripped == text:
            break
        text = stripped
    text = VERSION_TAIL_RE.sub('', text).strip()
    text = text or one_line(title, limit)
    if len(text) <= limit:
        return text
    cut = text[:limit - 1].rsplit(' ', 1)[0].rstrip(' ,;:·—-')
    return (cut or text[:limit - 1]) + '…'


def plain_sentence(text, limit=110):
    """Une phrase en français simple, sans chemin, empreinte, identifiant ni nom d'outil."""
    raw = one_line(text, 600)
    if not raw:
        return ''
    raw = PAREN_JARGON_RE.sub('', raw)
    for pattern, repl in JARGON_RE:
        raw = pattern.sub(repl, raw)
    raw = ' '.join(raw.split()).strip(' ,;:·—-')
    for sep in ('. ', ' ; ', ' : '):
        head = raw.split(sep, 1)[0].strip()
        if len(head) >= 24:
            raw = head
            break
    if not raw:
        return ''
    if len(raw) <= limit:
        return raw[0].upper() + raw[1:]
    cut = raw[:limit - 1].rsplit(' ', 1)[0].rstrip(' ,;:·—-')
    return (cut or raw[:limit - 1]) + '…'


def plain_result(result, limit=240):
    """Aperçu du résultat : le bloc « ## En clair » s'il existe (2 phrases de français courant), sinon le début."""
    text = str(result or '')
    m = re.search(r'^\s*##\s*En clair\s*$\s*(.+?)(?:^\s*##\s|\Z)', text, re.S | re.M)
    body = m.group(1) if m else text
    body = ' '.join(body.split())
    if not body:
        return ''
    if len(body) <= limit:
        return body
    cut = body[:limit - 1].rsplit(' ', 1)[0].rstrip(' ,;:·—-')
    return (cut or body[:limit - 1]) + '…'


def hms(ts):
    """Heure locale courte (« 19:16 ») d'un horodatage ; chaîne vide si absent."""
    return time.strftime('%H:%M', time.localtime(ts)) if isinstance(ts, (int, float)) and ts else ''


def delay_text(seconds):
    """Durée courte et lisible : « 4 min », « 1 h 20 »."""
    seconds = max(0, int(seconds))
    if seconds < 60:
        return 'moins d’une minute'
    if seconds < 3600:
        return '%d min' % (seconds // 60)
    return '%d h %02d' % (seconds // 3600, (seconds % 3600) // 60)


def short_title(title, limit=TITLE_MAX):
    """Titre court pour le téléphone : sans préfixe machine, sans la queue après « : » ou « — » quand elle est longue."""
    text = readable_title(title, limit)
    for sep in (' : ', ' — '):
        head = text.split(sep, 1)[0].strip()
        if 12 <= len(head) < len(text):
            return head
    return text


def parse_proof(body):
    """Constat vérifié d'un commentaire MC_PROOF_V1 : {'step': int|None, 'text': str} ou None (jamais deviné)."""
    raw = str(body or '').strip()
    if not raw.startswith(PROOF_MARK):
        return None
    try:
        data = json.loads(raw[len(PROOF_MARK):].split('\n', 1)[0])
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    step = data.get('step') if type(data.get('step')) is int else None
    text = ''
    for ref in data.get('refs') or []:
        if isinstance(ref, str) and ref.startswith('text:') and len(ref.strip()) > 5:
            text = ref[5:]
            break
    return {'step': step, 'text': ' '.join(str(text).split())}


def step_key(label):
    return hashlib.sha1(str(label or '').strip().casefold().encode('utf-8')).hexdigest()[:12]


def _words(text):
    return {w for w in re.findall(r'[a-zàâäéèêëîïôöùûüç0-9]+', str(text or '').lower()) if len(w) > 3}


def same_step(a, b):
    """Deux libellés disent-ils la même étape (assez de mots communs) ? Sert à ne pas répéter « suite »."""
    wa, wb = _words(a), _words(b)
    return bool(wa and wb and len(wa & wb) * 2 >= min(len(wa), len(wb)))


def refusal_phrase(closed):
    """Phrase simple d'une clôture refusée : ce qui reste à faire, jamais un code ni un chemin."""
    remaining = [str(x) for x in (closed or {}).get('remaining') or [] if x]
    if remaining:
        n = len(remaining)
        return 'clôture refusée : %d %s, GONA %s' % (n, 'étapes restent' if n > 1 else 'étape reste',
                                                    'les termine' if n > 1 else 'la termine')
    code = str((closed or {}).get('code') or '')
    for pattern, sentence in CAUSES:
        if pattern.search(code):
            return sentence
    return 'clôture refusée : GONA la refait'


EVENT_TEXT = {'created': 'Carte créée', 'promoted': 'Prête à démarrer', 'claimed': 'Prise en charge par l’agent',
              'spawned': 'Agent démarré', 'completed': 'Terminée', 'blocked': 'En attente', 'unblocked': 'Reprise',
              'gave_up': 'Abandonnée (trop d’échecs)', 'crashed': 'Essai échoué', 'timed_out': 'Essai interrompu',
              'reclaimed': 'Libérée (arrêt demandé)', 'archived': 'Archivée',
              'completion_blocked_plan': 'Clôture refusée (plan ou preuves)'}
STEP_KINDS = tuple(EVENT_TEXT) + ('heartbeat',)

AGENT_INSTRUCTIONS = (
    "Tu es le coordinateur du fil. Réponds toi-même aux questions courtes. Un travail long ou indépendant du fil "
    "(recherche, code, rapport, plusieurs étapes, plus de 2–3 minutes) se lance en TÂCHE DE FOND, sans le faire toi-même :\n"
    "  python3 {script} start --title \"<titre court>\" --done-when \"<condition de fin vérifiable>\" --brief-file - <<'EOF'\n"
    "  <brief complet : contexte, contraintes, livrable attendu>\n  EOF\n"
    "Puis réponds tout de suite (1–2 phrases : titre et ce que tu rendras) ; le fil reste libre et la pastille suit la carte. "
    "RÈGLE À TOI (24/12/2026) : Thibaud ne lit ses questions QUE dans l'onglet « À toi » de Mission Control. Une tâche qui attend une décision de Thibaud y a sa décision unique et répondable ; il y répond lui-même et la carte reprend seule. Ne recopie jamais la question d'une carte dans le fil, ne pose pas de question de décision dans le fil, et n'utilise pas reply pour répondre à une décision. reply sert seulement à transmettre une consigne ou un complément libre à une tâche : python3 {script} reply <t_id> --text \"<consigne>\". "
    "Autres commandes : list (état des tâches), stop <t_id>. Ne relance jamais deux fois la même tâche."
)


def worker_route(board_db, state_db, task, requested):
    """Reçus des sessions principales seulement, sans vision, compression ou sous-agents."""
    if requested not in WORKER_NAMES:
        return ''
    name = WORKER_NAMES[requested]
    pending = name + ' demandé · modèle effectif non confirmé'
    if not state_db:
        return pending
    try:
        with _ro(board_db) as c:
            events = c.execute("select kind,payload,created_at from task_events where task_id=? and "
                               "kind in ('created','model_override_set','owner_admitted') order by id", (task,))
            target = requested
            sessions = {}
            for kind, raw, created_at in events:
                data = json.loads(raw or '{}')
                if kind == 'owner_admitted' and data.get('session_id'):
                    sessions[data['session_id']] = target
                elif kind == 'model_override_set':
                    target = data.get('model') or requested
                elif kind == 'created':
                    default = implicit_pair(data, created_at)
                    target = default[0] if default else data.get('model_override') or requested
        if not sessions:
            return pending
        labels = []
        with _ro(state_db) as s:
            marks = ','.join('?' * len(sessions))
            for sid, model in s.execute("select session_id,model from session_model_usage "
                                        "where session_id in (%s) and coalesce(task,'')='' "
                                        "and api_call_count>0 order by first_seen" % marks, tuple(sessions)):
                actual = WORKER_NAMES.get(model, 'autre modèle')
                expected = WORKER_NAMES.get(sessions[sid])
                label = ('Repli %s → %s' % (expected, actual)
                         if expected and actual != expected else actual)
                if expected == 'Opus' and actual != expected:
                    label += ' (Opus indisponible ou abonnement non garanti, sans supplément)'
                if label not in labels:
                    labels.append(label)
        return ' · '.join(labels) or pending
    except (sqlite3.Error, OSError, ValueError, TypeError, AttributeError):
        return pending


def create_args(title, key, model=None):
    try:
        worker, provider = choose(model)
    except ValueError as exc:
        raise TaskError(str(exc)) from exc
    return ('create', '--body-file', '-', '--assignee', ASSIGNEE, '--tenant', TENANT,
            '--created-by', 'gona-chat', '--idempotency-key', key,
            '--model', worker, '--provider', provider,
            '--json', '--', title)


def _hermes_env():
    import os
    return {k: v for k, v in os.environ.items() if k not in ('HERMES_KANBAN_TASK', 'HERMES_KANBAN_WORKSPACE')}


class TaskError(ValueError):
    """Erreur montrable à l'utilisateur ou à l'agent."""


def pause_reason(card, reason=''):
    """Raison lisible (français simple, une phrase) d'une carte bloquée sans décision ouverte dans « À toi »."""
    kind = (card.get('block_kind') or '') if card else ''
    raw = str(reason or '')
    for pattern, sentence in CAUSES:
        if pattern.search(raw):
            return sentence
    detail = plain_sentence(raw, 100)
    if detail and ' ' not in detail:   # code ou mot isolé (« Initial_status ») : jamais montré tel quel
        detail = ''
    head = {'needs_input': 'GONA doit trancher',
            'capability': 'GONA doit reprendre',
            'transient': 'incident passager, GONA réessaie',
            'dependency': 'attend une autre carte'}.get(kind, 'GONA doit reprendre')
    if kind == 'dependency':
        return head
    return head + (' : ' + detail if detail else '')


def explain(card, state, reason='', att=None, stopped=False):
    """Raison d'une phrase, en français simple, propre à chaque état (jamais de question ici : elle vit dans À toi)."""
    card = card or {}
    progress = card.get('progress') or {}
    steps = progress.get('steps') or []
    if state == 'running':
        closed = card.get('closure') or {}
        if closed.get('verdict') == 'refused':
            return refusal_phrase(closed)
        if steps:
            done = sum(1 for s in steps if s.get('done'))
            nxt = plain_sentence(progress.get('next') or next((s.get('label') for s in steps if not s.get('done')), ''), 70)
            if done >= len(steps):
                nxt = re.sub(r'^(?:cl[ôo]ture|finalisation)\s*:\s*', '', nxt, flags=re.I)
                return 'clôture en cours' + (' : ' + nxt if nxt and not nxt.lower().startswith('termin') else '')
            text = 'étape %d sur %d' % (min(done + 1, len(steps)), len(steps))
            if nxt and not nxt.lower().startswith('étape'):
                text += ' : ' + nxt
            return text
        return 'démarrage'
    if state == 'scheduled':
        wake = card.get('scheduled_until')
        return time.strftime('Reprise le %d/%m/%Y à %H:%M', time.localtime(wake)) if wake else 'Sans échéance · reprise manuelle'
    if state == 'queued':
        parents = [p for p in (card.get('parents') or []) if p.get('status') != 'done' and p.get('id') != card.get('id')]
        if parents:
            first = readable_title(parents[0].get('title') or parents[0].get('id'), 54)
            return 'derrière « %s »%s' % (first, ' et %d autre%s' % (len(parents) - 1, 's' if len(parents) > 2 else '')
                                          if len(parents) > 1 else '')
        return 'démarre au prochain créneau'
    if state == 'waiting':
        return 'ta réponse dans l’onglet À toi'
    if state == 'blocked':
        if (att or {}).get('etat') == 'securite':
            return 'arrêt de sécurité, GONA n’y touche pas'
        return pause_reason(card, reason)
    if state == 'unconfirmed':
        at = ((card.get('life') or {}).get('at'))
        if isinstance(at, (int, float)) and at > 0:
            return 'sans nouvelles depuis %s · dernier signe à %s' % (delay_text(time.time() - at), hms(at))
        return 'sans nouvelles : aucun signe de vie enregistré'
    if state == 'partial':
        closed = card.get('closure') or {}
        left = closed.get('remaining') or []
        return ('plan incomplet : %d étape%s restante%s' % (len(left), 's' if len(left) > 1 else '', 's' if len(left) > 1 else '')
                if left else 'clôture incomplète, à régulariser')
    if state == 'failed':
        return plain_sentence(reason, 100) or 'a échoué'
    if state == 'stopped':
        if stopped or STOPPED_BY_HUMAN_RE.search(reason or ''):
            return 'arrêtée par Thibaud'
        return 'arrêtée'
    return ''


def pill_state(row, last_kind, stopped, decision_open=False):
    """État affiché d'après la carte Kanban (jamais stocké), en états simples et distincts :
    en cours · attend son tour · attend ton geste · bloquée côté GONA · terminée (+ échec, arrêtée, sans nouvelles).
    Une seule source de vérité pour « attend ton geste » : une décision RÉELLEMENT ouverte et répondable dans
    l'onglet « À toi » (`atoi.etat_carte`, passé par `decision_open`). Sans elle, la carte est « bloquée côté GONA »
    avec sa raison. Une carte en `triage` avec une décision ouverte attend le geste de Thibaud, pas GONA.
    « en cours » repose sur un signe de vie RÉEL et récent (battement, événement, preuve, plan) : le pid du worker
    n'est pas requis (les runs lancés par le répartiteur ne le renseignent pas) et un long appel d'outil ne fait pas
    un « signal perdu ». Au-delà de SIGNAL_MAX_AGE sans aucun signe : « sans nouvelles »."""
    status = (row or {}).get('status')
    if row is None:
        return 'failed'
    if status == 'done':
        return 'done'
    if status == 'archived':
        return 'stopped'
    if stopped:
        return 'stopped'
    if status == 'blocked':
        if last_kind == 'gave_up':
            return 'failed'
        if (row.get('block_kind') or '') == 'needs_input' and decision_open:
            return 'waiting'
        return 'blocked'
    if status in ('ready', 'todo'):
        return 'blocked' if last_kind == 'respawn_guarded' else 'queued'
    if status == 'scheduled':
        return 'scheduled'
    if status in ('triage', 'review'):
        return 'waiting' if decision_open else 'blocked'
    if status == 'running':
        life = row.get('life') or {}
        at = life.get('at') if life.get('at') else row.get('last_heartbeat_at')
        if isinstance(at, (int, float)) and -5 <= time.time() - at <= SIGNAL_MAX_AGE:
            return 'running'
    return 'unconfirmed'


class TaskBoard:
    def __init__(self, backend, kanban_path, state_db=None, cli=None, runner=subprocess.run, profile='gpt5'):
        """kanban_path : callable(board) -> chemin du kanban.db du board."""
        self.be = backend
        self.kanban_path = kanban_path
        self.state_db = state_db
        self.cli = cli
        self.runner = runner
        self.profile = profile
        self._reply_lock = RLock()
        with self.be._db() as c:
            c.executescript(SCHEMA)

    # -- réglages -----------------------------------------------------------
    def threshold(self):
        try:
            v = float(self.be.settings().get('task_cost_threshold') or DEFAULT_THRESHOLD)
        except ValueError:
            v = DEFAULT_THRESHOLD
        return v if v > 0 else DEFAULT_THRESHOLD

    def set_threshold(self, value):
        try:
            v = float(str(value).replace(',', '.').replace('$', '').strip())
        except ValueError:
            raise TaskError('Seuil invalide : un nombre de dollars, par exemple 5.')
        if not 0.1 <= v <= 500:
            raise TaskError('Seuil hors limites (0,10 à 500 $).')
        self.be._set('task_cost_threshold', repr(round(v, 2)))
        return round(v, 2)

    # -- CLI Hermes ---------------------------------------------------------
    def _cli(self, *args, stdin=None):
        cmd = [self.cli, '-p', self.profile, 'kanban', '--board', BOARD, *args]
        r = self.runner(cmd, input=stdin, capture_output=True, text=True, timeout=40, check=False, env=_hermes_env())
        if r.returncode:
            raise TaskError('Commande Kanban refusée (%s)' % one_line(r.stderr or r.stdout or 'sans message', 140))
        return r.stdout

    # -- lecture Kanban -----------------------------------------------------
    def _card(self, board, task):
        """(ligne carte, dernier événement d'état, dernier motif d'attente) ; (None, None, '') si carte absente."""
        path = self.kanban_path(board)
        if not path or not Path(path).is_file():
            return None, None, ''
        try:
            with _ro(path) as c:
                c.row_factory = sqlite3.Row
                row = c.execute('select * from tasks where id=?', (task,)).fetchone()
                if row is None:
                    return None, None, ''
                last = c.execute("select kind from task_events where task_id=? and kind in "
                                 "('completed','blocked','unblocked','gave_up','claimed','promoted','crashed','timed_out','respawn_guarded') "
                                 "order by id desc limit 1", (task,)).fetchone()
                why = c.execute("select id,payload from task_events where task_id=? and kind='blocked' order by id desc limit 1",
                                (task,)).fetchone()
                reason = ''
                if why:
                    try:
                        reason = str(json.loads(why['payload'] or '{}').get('reason') or '')
                    except ValueError:
                        reason = ''
                card = dict(row)
                card['board'] = board
                if card['status'] in ('blocked', 'scheduled') or (last and last['kind'] == 'respawn_guarded'):
                    card['locked'] = bool(kanban_attente.arret_humain(c, task) or atoi.verrou_securite(c, task))
                card['decision_id'] = str(why['id']) if why else None
                card['progress'] = self._progress(c, task)
                card['closure'] = closure_of(c, card)
                card['parents'] = self._parents(c, task)
                self._traces(c, task, card)
                if not str(card.get('result') or '').strip():
                    card['result'] = self._fallback_result(c, task)
                return card, (last['kind'] if last else None), reason
        except sqlite3.Error:
            return None, None, ''

    @staticmethod
    def _parents(c, task):
        """Cartes parentes (dépendances) : identifiant, titre, état. Sert à dire derrière quoi une carte attend."""
        try:
            rows = c.execute("select p.id, p.title, p.status from task_links l join tasks p on p.id = l.parent_id "
                             "where l.child_id=? order by l.rowid", (task,)).fetchall()
        except sqlite3.Error:
            return []
        return [{'id': r['id'], 'title': r['title'] or r['id'], 'status': r['status']} for r in rows]

    @staticmethod
    def _progress(c, task):
        for row in c.execute("select payload,created_at from task_events where task_id=? and kind='heartbeat' "
                             "and json_valid(payload) and json_extract(payload,'$.note') like ? order by id desc",
                             (task, PLAN_MARK + '%')):
            try:
                note = json.loads(row['payload']).get('note')
                if not isinstance(note, str) or not note.startswith(PLAN_MARK) or len(note) > 10000:
                    continue
                plan = normalize_plan(json.loads(note[len(PLAN_MARK):]))
            except (TypeError, ValueError):
                continue
            return dict(plan, updated_at=row['created_at'])
        return None

    @staticmethod
    def _traces(c, task, card):
        """Signe de vie et dernier résultat VÉRIFIÉ, relus dans le Kanban (aucune invention) :
        - signe de vie : battement (carte ou événement), commentaire d'agent, preuve MC_PROOF_V1, événement du worker, plan ;
        - dernier résultat : dernière preuve MC_PROOF_V1 (constat), sinon dernière étape cochée du plan.
        Un commentaire de Thibaud, une carte bloquée ou une décision ne sont JAMAIS comptés comme signe de vie du worker."""
        life_at, life_src = 0.0, ''
        card['life'] = {'at': None, 'source': ''}
        card['last_result'] = None

        def mark(ts, src):
            nonlocal life_at, life_src
            if isinstance(ts, (int, float)) and ts > life_at:
                life_at, life_src = float(ts), src

        mark(card.get('last_heartbeat_at'), 'battement')
        result = None
        try:
            row = c.execute("select max(created_at) from task_events where task_id=? and kind='heartbeat'", (task,)).fetchone()
            if row and row[0]:
                mark(row[0], 'battement')
        except sqlite3.Error:
            pass
        try:
            for r in c.execute('select id, author, body, created_at from task_comments where task_id=? '
                               'order by id desc limit 60', (task,)):
                proof = parse_proof(r['body'])
                if proof is None:
                    if str(r['author'] or '') not in ('thibaud', 'mission-control'):
                        mark(r['created_at'], 'commentaire')
                    continue
                mark(r['created_at'], 'preuve')
                if result is None and proof['text']:
                    result = {'at': float(r['created_at']), 'text': plain_sentence(proof['text'], 140), 'source': 'preuve'}
        except sqlite3.Error:
            pass
        try:
            for e in c.execute('select kind, payload, created_at from task_events where task_id=? order by id desc limit 60', (task,)):
                kind = e['kind']
                if kind == 'commented':
                    try:
                        author = str(json.loads(e['payload'] or '{}').get('author') or '')
                    except (ValueError, TypeError, AttributeError):
                        author = ''
                    if author and author != 'thibaud':
                        mark(e['created_at'], 'commentaire')
                elif kind in ('heartbeat', 'worker_result', 'attached', 'claimed', 'spawned', 'worker_bound',
                              'owner_admitted', 'completion_blocked_plan'):
                    mark(e['created_at'], 'événement')
        except sqlite3.Error:
            pass
        prog = card.get('progress') or {}
        if prog.get('updated_at') and prog['updated_at'] >= life_at:
            life_at, life_src = float(prog['updated_at']), 'plan'   # même instant qu'un battement : c'est le plan qui parle
        steps = prog.get('steps') or []
        if result is None and steps and prog.get('updated_at'):
            done = [s for s in steps if s.get('done')]
            if done:
                label = plain_sentence(done[-1].get('label'), 140)
                if label:
                    result = {'at': float(prog['updated_at']), 'text': label, 'source': 'étape'}
        closed = card.get('closure') or {}
        if closed.get('verdict') == 'refused':
            try:
                row = c.execute("select max(created_at) from task_events where task_id=? "
                                "and kind='completion_blocked_plan'", (task,)).fetchone()
                if row and row[0]:
                    closed['at'] = float(row[0])
            except sqlite3.Error:
                pass
        card['life'] = {'at': life_at or None, 'source': life_src}
        card['last_result'] = result

    @staticmethod
    def _decision(card, state, reason):
        """Aucune décision n’est affichée ni répondue hors de « À toi » (règle 24/12/2026) : la fiche montre un statut
        neutre et un lien vers « À toi » (`atoi.etat_carte`), jamais la question ni un formulaire de réponse."""
        return None

    @staticmethod
    def _fallback_result(c, task):
        """Carte sans champ result : résumé de l'événement completed, puis du dernier essai, puis du dernier
        worker_result, puis du dernier commentaire. Chaîne vide si rien n'existe."""
        def payload(row):
            try:
                p = json.loads(row[0] or '{}')
            except (ValueError, TypeError):
                return {}
            return p if isinstance(p, dict) else {}
        for kind in ('completed', 'worker_result'):
            for row in c.execute('select payload from task_events where task_id=? and kind=? order by id desc limit 5', (task, kind)):
                p = payload(row)
                text = str(p.get('summary') or p.get('result') or '').strip()
                if text:
                    return text
            if kind == 'completed':
                try:
                    r = c.execute("select summary from task_runs where task_id=? and coalesce(summary,'')!='' "
                                  "order by id desc limit 1", (task,)).fetchone()
                except sqlite3.Error:
                    r = None
                if r and str(r[0]).strip():
                    return str(r[0])
        r = c.execute("select body from task_comments where task_id=? and coalesce(body,'')!='' order by id desc limit 1",
                      (task,)).fetchone()
        return str(r[0]) if r else ''

    def _steps(self, board, task, limit=14):
        path = self.kanban_path(board)
        out = []
        try:
            with _ro(path) as c:
                c.row_factory = sqlite3.Row
                for e in c.execute('select kind,payload,created_at from task_events where task_id=? and kind in (%s) '
                                   'order by id desc limit 60' % ','.join('?' * len(STEP_KINDS)), (task, *STEP_KINDS)):
                    try:
                        p = json.loads(e['payload'] or '{}')
                    except ValueError:
                        p = {}
                    if e['kind'] == 'heartbeat':
                        raw = p.get('note') if isinstance(p, dict) else ''
                        if isinstance(raw, str) and raw.startswith(PLAN_MARK):
                            continue
                        note = one_line(raw, 160)
                        if not note:
                            continue
                        out.append({'ts': e['created_at'], 'text': 'Point : ' + note})
                    else:
                        detail = one_line((p.get('reason') or p.get('summary') or p.get('error')) if isinstance(p, dict) else '', 140)
                        label = EVENT_TEXT[e['kind']]
                        if e['kind'] == 'completion_blocked_plan' and isinstance(p, dict):
                            detail = one_line('; '.join(str(x) for x in (p.get('problems') or [])) or p.get('code'), 200)
                        if e['kind'] in ('timed_out', 'gave_up') and isinstance(p, dict):
                            cause, cause_detail = failure_cause(p)
                            if cause == 'iterations':
                                label = 'Limite de tours atteinte' if e['kind'] == 'timed_out' else 'Abandonnée (limite de tours)'
                                detail = cause_detail
                            elif cause == 'deadline':
                                label = 'Essai hors délai' if e['kind'] == 'timed_out' else 'Abandonnée (délai)'
                                detail = cause_detail
                        out.append({'ts': e['created_at'], 'text': label + (' : ' + detail if detail else '')})
                    if len(out) >= limit:
                        break
                comments = [{'ts': r['created_at'], 'author': r['author'], 'text': one_line(r['body'], 400)}
                            for r in c.execute('select author,body,created_at from task_comments where task_id=? '
                                               'order by id desc limit 8', (task,))]
        except sqlite3.Error:
            return [], []
        return list(reversed(out)), list(reversed(comments))

    def cost(self, board, task):
        """Coût en dollars : sessions de la carte et leurs sous-sessions (state.db, lecture seule)."""
        if not self.state_db or not Path(self.state_db).is_file():
            return 0.0
        ids = set()
        try:
            with _ro(self.kanban_path(board)) as c:
                for r in c.execute("select payload from task_events where task_id=? and kind='owner_admitted'", (task,)):
                    try:
                        sid = json.loads(r[0] or '{}').get('session_id')
                    except ValueError:
                        sid = None
                    if sid:
                        ids.add(sid)
                r = c.execute('select session_id from tasks where id=?', (task,)).fetchone()
                if r and r[0]:
                    ids.add(r[0])
            if not ids:
                return 0.0
            marks = ','.join('?' * len(ids))
            with _ro(self.state_db) as s:
                row = s.execute('select coalesce(sum(coalesce(actual_cost_usd, estimated_cost_usd, 0)),0) from sessions '
                                'where id in (%s) or parent_session_id in (%s)' % (marks, marks), (*ids, *ids)).fetchone()
            return round(float(row[0] or 0), 4)
        except sqlite3.Error:
            return 0.0

    # -- vues ---------------------------------------------------------------
    def _links(self, c):
        return c.execute('select * from bg_tasks order by created desc').fetchall()

    def chat_linked(self):
        """Cartes liées à un fil du chat : {carte: conversation}. Leurs jalons (blocage compris) sont postés
        par `tasks._milestones` dans leur fil d'origine : le Feed ne double pas le message."""
        try:
            with self.be._db() as c:
                return {r['task']: r['conv'] for r in c.execute('select task, conv from bg_tasks')}
        except Exception:
            return {}

    def view(self, link, detail=False):
        card, last, reason = self._card(link['board'], link['task'])
        return self._item(card, link, last, reason, detail=detail)

    def _item(self, card, link, last, reason, detail=False):
        """Une tâche visible : état simple, qui doit agir, raison en une phrase. Aucune question ici (elle vit dans À toi)."""
        board = (card or {}).get('board') or link.get('board') or BOARD
        task = (card or {}).get('id') or link['task']
        try:
            att = atoi.etat_carte(task, board)
        except Exception:
            att = {'etat': 'aucune', 'texte': '', 'lien': None, 'lot': None}
        decision_open = att.get('etat') == 'atoi'
        stopped = link.get('stopped') or 0
        state = pill_state(card, last, stopped, decision_open=decision_open)
        closed = (card or {}).get('closure')
        if state == 'done' and closed and closed['verdict'] == 'partial' and not closed.get('regularised'):
            state = 'partial'   # jamais « terminée » : le plan final n'est pas complet
        if card:
            card['closure'] = closed
        if state == 'blocked' and STOPPED_BY_HUMAN_RE.search(reason or ''):
            state = 'stopped'   # arrêtée par Thibaud ou depuis le chat : personne n'a à agir
        title = readable_title(link.get('title') or (card or {}).get('title') or task)
        detail_text = explain(card, state, reason, att=att, stopped=bool(stopped))
        if state == 'blocked' and last == 'respawn_guarded':
            detail_text = 'En file, démarrage suspendu. Une consigne ne lève pas cette protection.'
        finished = state in ('done', 'failed', 'partial', 'stopped')
        prog = (card or {}).get('progress') or {}
        steps = prog.get('steps') or []
        remaining = [plain_sentence(s.get('label'), 80) for s in steps if not s.get('done')]
        remaining = [x for x in remaining if x]
        life = dict((card or {}).get('life') or {'at': None, 'source': ''})
        life['age'] = int(max(0, time.time() - life['at'])) if isinstance(life.get('at'), (int, float)) and life['at'] else None
        life['fresh'] = bool(life['age'] is not None and life['age'] <= SIGNAL_MAX_AGE)
        planned = plain_sentence(prog.get('next'), 80)
        current, after = '', ''
        if state in OPEN_STATES:
            closed_now = (card or {}).get('closure') or {}
            if state == 'running' and closed_now.get('verdict') == 'refused':
                phrase = refusal_phrase(closed_now)
                current = phrase[:1].upper() + phrase[1:] + '.'
            else:
                current = planned or (remaining[0] if remaining else '')
                if remaining:
                    if not planned or same_step(planned, remaining[0]):
                        after = remaining[1] if len(remaining) > 1 else ''
                    else:
                        after = remaining[0]
        status = (card or {}).get('status')
        manageable = bool(board == BOARD and card and card.get('tenant') == TENANT and card.get('assignee') == ASSIGNEE
                          and (status in ('blocked', 'scheduled') or (status == 'ready' and last == 'respawn_guarded')))
        item = {'task': task, 'board': board, 'title': title,
                'done_when': link.get('done_when') or '', 'origin': link.get('origin'), 'conv': link.get('conv'),
                'created': link.get('created') or (card or {}).get('created_at'),
                'closed_at': (card or {}).get('completed_at'),
                'last_heartbeat_at': (card or {}).get('last_heartbeat_at'),
                'life': life, 'last_result': (card or {}).get('last_result'), 'current': current, 'next_step': after,
                'can_stop': bool(link.get('conv') or link.get('origin')) and state in OPEN_STATES and not decision_open and att.get('etat') != 'securite',
                'manageable': manageable,
                'can_retry': manageable and not card.get('locked') and state != 'stopped' and att.get('etat') != 'securite',
                'state': state, 'label': LABELS[state], 'who': WHO.get(state, ''), 'status': (card or {}).get('status'),
                'question': '',   # règle À toi : la question n'est jamais affichée hors de « À toi »
                'detail': detail_text, 'reason': detail_text,
                'atoi': att if decision_open else {'etat': 'aucune', 'texte': '', 'lien': None, 'lot': None},
                'progress': (card or {}).get('progress'), 'decision': self._decision(card, state, reason), 'closure': closed,
                'parents': [p['id'] for p in (card or {}).get('parents') or []],
                'result': plain_result((card or {}).get('result')) if finished else ''}
        if detail:
            item['worker_route'] = worker_route(self.kanban_path(board), self.state_db, task,
                                                (card or {}).get('model_override'))
            steps, comments = self._steps(board, task)
            item.update(steps=steps, comments=comments, cost=self.cost(board, task), threshold=self.threshold())
        return item

    def _board_cards(self):
        """Cartes du board gona (tenant arpagona, agent gpt5) : toutes les ouvertes, et les terminées des dernières 24 h.
        Source unique de la liste : une carte née d'une décision (jamais liée au chat) et une carte finie du jour sont vues."""
        path = self.kanban_path(BOARD)
        if not path or not Path(path).is_file():
            return []
        since = time.time() - DONE_WINDOW
        out = []
        try:
            with _ro(path) as c:
                c.row_factory = sqlite3.Row
                for row in c.execute(
                        "select id from tasks where tenant=? and assignee=? and (status not in ('done','archived') "
                        "or (status='done' and coalesce(completed_at, (select max(created_at) from task_events e "
                        "where e.task_id=tasks.id and e.kind='completed'), created_at) >= ?)) "
                        "order by coalesce(completed_at, created_at) desc limit 80", (TENANT, ASSIGNEE, since)):
                    out.append(row['id'])
        except sqlite3.Error:
            return []
        return out

    def _unlinked_running(self, linked):
        """Plus de liste séparée : _board_cards couvre déjà toutes les cartes ouvertes (liées ou non). Clé gardée vide."""
        return []

    @staticmethod
    def presence_of(items, extra=()):
        """Présence de GONA : UN état, des nombres exacts, sans doublon (clé = identifiant de carte).
        working = signal récent ; waiting = une réponse t'est demandée ; blocked = bloquée côté GONA ;
        stale = signal périmé (jamais « travail ») ; queued = attend son tour (rien ne tourne) ; rest = rien d'ouvert."""
        by = {}
        for i in items:
            by.setdefault(i['state'], set()).add(i['task'])
        working = by.get('running', set()) | {e['task'] for e in extra}
        groups = {'working': working, 'waiting': by.get('waiting', set()), 'blocked': by.get('blocked', set()),
                  'stale': by.get('unconfirmed', set()), 'queued': by.get('queued', set())}
        n = {k: len(v) for k, v in groups.items()}
        # Le compteur des blocages reste consultable, sans piloter le voyant.
        mode = next((k for k in ('working', 'waiting', 'stale', 'queued') if n[k]), 'rest')
        return dict(n, mode=mode, count=n[mode] if mode != 'rest' else 0,
                    tasks={k: sorted(v) for k, v in groups.items()})

    def snapshot(self):
        with self.be._db() as c:
            links = {l['task']: dict(l) for l in self._links(c)}
        present = self._board_cards()
        items, seen, deferred = [], set(), []
        for tid in present:
            card, last, reason = self._card(BOARD, tid)
            if card is None:
                continue
            link = links.get(tid) or {'task': tid, 'board': BOARD, 'title': '', 'done_when': '', 'origin': None,
                                      'conv': None, 'created': card.get('created_at'), 'stopped': 0}
            if card['status'] == 'archived':
                continue
            target = deferred if card['status'] == 'scheduled' else items
            target.append(self._item(card, link, last, reason))
            seen.add(tid)
        # Cartes liées au chat absentes du board (autre board, archivée) : gardées pour l'historique du fil, bornées.
        others = []
        for tid, link in links.items():
            if tid in seen:
                continue
            card, last, reason = self._card(link['board'], tid)
            if card is None or card.get('status') != 'done':
                continue
            others.append(self._item(card, link, last, reason))
        rank = {s: i for i, s in enumerate(STATE_ORDER)}
        opened = sorted([i for i in items if i['state'] in OPEN_STATES],
                        key=lambda i: (rank.get(i['state'], 9), -(i.get('created') or 0)))
        partials = [i for i in items if i['state'] == 'partial'] + [i for i in others if i['state'] == 'partial']
        closed = sorted([i for i in others if i['state'] != 'partial']
                        + [i for i in items if i['state'] not in OPEN_STATES and i['state'] != 'partial'],
                        key=lambda i: -(i.get('closed_at') or i.get('created') or 0))
        shown = opened + partials + closed[:DONE_LIMIT]
        counts = {}
        for i in shown:
            counts[i['state']] = counts.get(i['state'], 0) + 1
        open_counts = {}
        for i in items:
            if i['state'] in OPEN_STATES:
                open_counts[i['state']] = open_counts.get(i['state'], 0) + 1
        return {'tasks': shown, 'deferred': deferred, 'running': open_counts.get('running', 0),
                'waiting': open_counts.get('waiting', 0),
                'blocked': open_counts.get('blocked', 0),
                'queued': open_counts.get('queued', 0),
                'paused': open_counts.get('blocked', 0),   # ancien nom de « bloquée côté GONA », gardé pour les lecteurs existants
                'unconfirmed': open_counts.get('unconfirmed', 0),
                'partial': counts.get('partial', 0),
                'done_recent': sum(1 for i in shown if i['state'] in ('done', 'partial')),
                'threshold': self.threshold(), 'extra': [], 'presence': self.presence_of(items)}

    def get(self, task):
        """Fiche d'une carte : liée au chat ou née d'une décision (même sans lien), toujours relue dans le Kanban."""
        if not isinstance(task, str) or not ID_RE.fullmatch(task):
            raise TaskError('Identifiant de tâche invalide.')
        with self.be._db() as c:
            link = c.execute('select * from bg_tasks where task=?', (task,)).fetchone()
        if link is not None:
            return self.view(dict(link), detail=True)
        card, last, reason = self._card(BOARD, task)
        if card is None or (card.get('tenant') not in (None, '', TENANT)) or (card.get('assignee') not in (None, '', ASSIGNEE)):
            raise TaskError('Tâche inconnue de ce fil.')
        return self._item(card, {'task': task, 'board': BOARD, 'title': '', 'done_when': '', 'origin': None, 'conv': None,
                                 'created': card.get('created_at'), 'stopped': 0}, last, reason, detail=True)

    def _link(self, task):
        if not isinstance(task, str) or not ID_RE.fullmatch(task):
            raise TaskError('Identifiant de tâche invalide.')
        with self.be._db() as c:
            link = c.execute('select * from bg_tasks where task=?', (task,)).fetchone()
        if link is None:
            raise TaskError('Tâche inconnue de ce fil.')
        return link

    # -- actions ------------------------------------------------------------
    def start(self, title, done_when, brief, conv, origin, model=None):
        title, done_when, brief = (str(x or '').strip() for x in (title, done_when, brief))
        if not title or len(title) > 160:
            raise TaskError('Titre requis (160 caractères max).')
        if not done_when or len(done_when) > 600:
            raise TaskError('Condition de fin requise (600 caractères max).')
        if not brief or len(brief) > 12000:
            raise TaskError('Brief requis (12 000 caractères max).')
        snap = self.snapshot()
        if sum(1 for t in snap['tasks'] if t['state'] in OPEN_STATES) >= OPEN_CAP:
            raise TaskError('Déjà %d tâches ouvertes : attends qu’une se termine ou arrête-en une.' % OPEN_CAP)
        key = 'mcchat-%s-%s' % (origin or 'x', hashlib.sha1(title.encode()).hexdigest()[:8])
        atoi_py = str(Path(__file__).with_name('atoi.py'))
        body = ('%s\n\n## Condition de fin\n%s\n\n## Contexte\nTâche lancée depuis le chat de Mission Control GONA '
                '(message d’origine : %s). RÈGLE À TOI (24/12/2026) : Thibaud ne lit ses questions QUE dans l’onglet « À toi ». '
                'Si tu as besoin d’une décision de Thibaud, crée-la dans « À toi » AVANT de bloquer la carte, avec cet appel : '
                'python3 %s demander --carte <ton id de carte> --board gona --question "… ?" --contexte "…" --reco oui|non '
                '--choix-oui "ce que veut dire Oui" --choix-non "ce que veut dire Non" (question claire d’une phrase qui finit '
                'par « ? », contexte et conséquences utiles, recommandation). Si l’appel échoue, ne bloque pas : continue ce que '
                'tu peux et signale-le. Ensuite bloque la carte avec kanban_block(kind=needs_input, reason="En attente de ta '
                'réponse dans À toi (lot <lot>)") : ce motif est NEUTRE — aucune question, aucun choix, aucune conséquence. '
                'La question, le contexte, la recommandation et les choix vivent UNIQUEMENT dans « À toi ». '
                'Ne demande jamais de décision pour un budget de tour ou un blocage technique récupérable : réessaie ou dégrade '
                'proprement. Ne lève jamais un verrou de sécurité, ne propose aucun mouvement machine sur une carte arrêtée pour '
                'sécurité, ne relance jamais une carte arrêtée par Thibaud, et n’approuve jamais à la place de Thibaud. '
                'Publie le plan au départ puis à chaque étape validée avec kanban_heartbeat(note=…). '
                'La note commence par MC_PLAN_V1 suivi d’un espace et d’un objet JSON, par exemple '
                '{"steps":[{"label":"Lire la source","done":false}],"next":"Lire la source"}. '
                'Envoie toujours tout le plan (y compris les étapes déjà validées), ne coche qu’après vérification. '
                'PREUVES : après chaque étape validée, poste UN commentaire `kanban_comment(body="MC_PROOF_V1 '
                '{\\"step\\": N, \\"refs\\": [...]}")` (refs : file:/chemin/absolu produit pendant ce run, commit:<sha>, '
                'url:https://…, card:t_…, comment:<id>, text:<constat 40 car. minimum>) ; à la clôture, joins aussi '
                'metadata.proofs = [{"step": N, "refs": [...]}] pour chaque étape. Un plan complet sans preuve est refusé. '
                'Après 4 refus identiques, la carte passe en blocage technique pour GONA : n’insiste pas. '
                'kanban_block(kind="needs_input") exige une décision ouverte dans « À toi » (atoi.py demander) ; sinon '
                'bloque en technique avec kind="capability" ou "transient". '
                'Au terme : résumé court, livrables (chemins) et preuve de la condition de fin. '
                'Pour le résultat (kanban_complete(result=…)) : commence par « ## En clair » — 2 phrases de français courant, '
                'au plus 300 caractères : ce qui est fait et ce que Thibaud peut regarder ou faire. Aucun jargon, aucun code, '
                'aucun chemin, aucun identifiant, aucun chiffre de mesure, aucune note de jury. AUCUNE QUESTION dans le résultat, ni choix Oui/Non, ni recommandation de décision : la décision vit dans « À toi ». Au plus, si une décision est ouverte, la phrase neutre « Décision ouverte dans À toi ». Puis « ## À retenir » (Résultat / Impact / Décision ou Recommandation) '
                '« ## Détails » avec tout le technique, complet (chiffres, commandes, chemins, preuves) : ces deux sections '
                'restent internes, jamais affichées. '
                'LIVRABLE VISUEL : Thibaud lit les cartes sur son téléphone. Si la tâche produit une vidéo ou une image, '
                'montre-la en tête du compte rendu : déclare le fichier par une ligne « MEDIA: /chemin/absolu/fichier.mp4 » '
                'dans le résultat, ou joins-le à la carte (kanban_attach) — il s’affiche automatiquement avec son lecteur '
                'ou en grand. Pour une vidéo, dépose une affiche image à côté (Apercu.jpg) : elle sert de vignette. '
                'Ne cite jamais un chemin dans « En clair » : le média s’affiche tout seul. S’il n’y a ni vidéo ni image '
                'pertinente, n’en invente pas : le texte court suffit.' % (brief, done_when, origin or 'inconnu', atoi_py))
        out = self._cli(*create_args(title, key, model), stdin=body)
        try:
            data = json.loads(out)
            task = data.get('id') or data.get('task_id') or (data.get('task') or {}).get('id')
        except (ValueError, AttributeError):
            m = ID_RE.search(out or '')
            task = m.group(0) if m else None
        if not task or not ID_RE.fullmatch(task):
            raise TaskError('Carte créée mais identifiant illisible.')
        with self.be._lock, self.be._db() as c:
            c.execute('insert or ignore into bg_tasks(task,board,conv,origin,title,done_when,created) values(?,?,?,?,?,?,?)',
                      (task, BOARD, conv, origin, title, done_when, time.time()))
        return {'ok': True, 'task': task, 'board': BOARD, 'title': title, 'state': 'queued'}

    def manage(self, task, action, *, text=None, until=None, lot=None):
        """Action du propriétaire dans le suivi, jamais un vote À toi."""
        with self._reply_lock:
            item = self.get(task)
            if not item['manageable'] or item['atoi'].get('lot') != lot:
                raise TaskError('Carte ou décision modifiée. Actualise la fiche.')
            if action == 'continue' and item['can_retry']:
                if not isinstance(text, str):
                    raise TaskError('Consigne attendue.')
                return self._reply(task, text, None, follow=item)
            if item['status'] == 'scheduled':
                raise TaskError('Carte déjà reportée.')
            if action == 'archive':
                self._cli('archive', task)
                expected, note = 'archived', 'Carte archivée. Son historique est conservé.'
            elif action == 'schedule' and item['can_retry']:
                args = []
                if until is not None:
                    try:
                        date = datetime.fromisoformat(str(until).replace('Z', '+00:00'))
                        if date.tzinfo is None or date.timestamp() <= time.time():
                            raise ValueError
                    except (ValueError, OverflowError, OSError):
                        raise TaskError('Choisis une date future.')
                    args = ['--until', date.isoformat(timespec='seconds')]
                self._cli('schedule', task, *args, 'Report demandé par Thibaud depuis le suivi')
                expected, note = 'scheduled', 'Carte reportée.'
            else:
                raise TaskError('Action indisponible sur cette carte.')
            card, _, _ = self._card(BOARD, task)
            if not card or card['status'] != expected:
                raise TaskError('Changement non confirmé. Actualise la liste.')
            if lot:
                atoi.fermer(card=task, motif=note)
            return {'ok': True, 'task': task, 'status': expected, 'note': note}

    def reply(self, task, text, decision_id=None):
        with self._reply_lock:
            return self._reply(task, text, decision_id)

    def _reply(self, task, text, decision_id, follow=None):
        """Réponse ciblée : commentaire + reprise de la carte qui attend. Jamais d'effet sur une autre carte."""
        text = str(text or '').strip()
        if not text:
            raise TaskError('Réponse vide.')
        if len(text) > 8000:
            raise TaskError('Réponse trop longue (8 000 caractères max).')
        link = self._link(task) if decision_id is not None else None
        board = BOARD if follow else (link['board'] if link else self._board_of(task))
        card, last, reason = self._card(board, task)
        if card is None:
            raise TaskError('Carte introuvable.')
        if follow and (card['status'] != follow['status'] or card.get('locked')):
            raise TaskError('Reprise refusée. Actualise la fiche.')
        # La carte a pu changer depuis l’ouverture du brouillon de consigne.
        with self.be._db() as c:
            stopped = c.execute('select stopped from bg_tasks where task=?', (task,)).fetchone()
        if (stopped and stopped[0]) or card.get('status') in ('done', 'cancelled', 'archived'):
            raise TaskError('Cette tâche est arrêtée ou terminée.')
        if card.get('status') in ('blocked', 'scheduled'):
            gate = atoi.etat_carte(task, board).get('etat')
            if card.get('locked') or gate == 'securite' or STOPPED_BY_HUMAN_RE.search(reason or ''):
                raise TaskError('Cette tâche est arrêtée. Aucune reprise autorisée.')
            if gate == 'atoi' and not follow:
                raise TaskError('Cette carte attend une réponse dans « À toi ».')
        if decision_id is not None:
            decision = self._decision(card, pill_state(card, last, link['stopped'] if link else 0), reason)
            if decision is None or decision['id'] != decision_id:
                raise TaskError('Une décision se prend uniquement dans « À toi ».')
            # Persist the decision identity with the response. A retry after a CLI failure
            # may resume the same confirmation, but cannot append another response.
            suffix = '\n\n[Confirmation #' + decision_id + ']'
            with _ro(self.kanban_path(board)) as c:
                previous = c.execute("select body from task_comments where task_id=? and author='thibaud' "
                                     "and substr(body, -?)=? order by id desc limit 1",
                                     (task, len(suffix), suffix)).fetchone()
            if previous and previous[0] != text + suffix:
                raise TaskError('Une autre réponse est déjà enregistrée pour cette décision.')
            if not previous:
                self._cli('comment', '--author', 'thibaud', task, '--', text + suffix)
        else:
            self._cli('comment', '--author', 'thibaud', task, '--', text)
        if follow:
            fresh, _, _ = self._card(board, task)
            if not fresh or fresh.get('locked') or fresh['status'] != card['status']:
                raise TaskError('Consigne enregistrée. État modifié ou arrêt protégé, aucune reprise demandée.')
        if follow and follow['atoi'].get('lot'):
            lot = atoi.etat_lot(follow['atoi']['lot']) or {}
            if lot.get('card') != task or not lot.get('source_key') or lot.get('ferme'):
                raise TaskError('Consigne enregistrée. Décision modifiée, actualise la fiche.')
            atoi.fermer(cle=lot['source_key'], motif='Consigne libre reçue à la place du choix, sans validation.')
        if (card.get('status') == 'blocked' and (card.get('block_kind') or '') == 'needs_input'
                and atoi.etat_carte(task, board).get('etat') in ('atoi', 'repondu')):
            raise TaskError('Cette carte attend une réponse dans « À toi » : réponds-y, la carte reprendra seule.')
        resumed = False
        if card['status'] in ('blocked', 'scheduled'):
            self._cli('unblock', task, '--reason', 'Réponse de Thibaud dans le chat')
            current, _, _ = self._card(board, task)
            if not current or current['status'] in ('blocked', 'scheduled', 'archived'):
                raise TaskError('Consigne enregistrée, reprise non confirmée.')
            resumed = True
        with self.be._lock, self.be._db() as c:
            c.execute('update bg_tasks set stopped=0 where task=?', (task,))
        return {'ok': True, 'task': task, 'resumed': resumed,
                'note': 'Réponse transmise, la tâche reprend.' if resumed else
                ('Tâche déjà terminée : réponse notée en commentaire.' if card['status'] == 'done' else 'Réponse notée en commentaire.')}

    def _board_of(self, task):
        """Board d'une carte : lien du fil, sinon carte citée dans un compte rendu du fil (T1)."""
        if not isinstance(task, str) or not ID_RE.fullmatch(task):
            raise TaskError('Identifiant de tâche invalide.')
        with self.be._db() as c:
            link = c.execute('select board from bg_tasks where task=?', (task,)).fetchone()
            if link:
                return link['board']
            for r in c.execute("select ref from messages where role='notice' and kind='kanban' and ref like ? order by id desc limit 5",
                               ('%' + task + '%',)):
                try:
                    ref = json.loads(r['ref'] or '{}')
                except ValueError:
                    continue
                if ref.get('task') == task and ref.get('board') in ('default', BOARD, 'gona-core-rd'):
                    return ref['board']
        raise TaskError('Cette carte n’appartient pas à ce fil.')

    def _atomic_stop(self, board, task, reason):
        """Arrêt humain atomique : bloque d'abord (une transaction), puis tue et vérifie l'arbre worker.

        Remplace l'ancienne paire `reclaim` puis `block` (fenêtre où un tick du dispatcher
        pouvait relancer la carte, et `block` ne tuait pas le worker). Le script vit à côté de
        ce module ; GONA_HUMAN_STOP_SCRIPT / GONA_HUMAN_STOP_PYTHON permettent de le surcharger.
        """
        import os
        import sys
        from pathlib import Path
        script = Path(os.environ.get('GONA_HUMAN_STOP_SCRIPT') or Path(__file__).with_name('gona_human_stop.py'))
        default_py = Path.home() / '.openclaw/workspace/hermes-agent/venv/bin/python'
        py = os.environ.get('GONA_HUMAN_STOP_PYTHON') or (str(default_py) if default_py.is_file() else sys.executable)
        r = self.runner([py, str(script), '--board', board, '--task', task, '--reason', reason,
                         '--by', 'thibaud', '--json'], capture_output=True, text=True, timeout=40,
                        check=False, env=_hermes_env())
        try:
            data = json.loads((r.stdout or '').strip().splitlines()[-1]) if (r.stdout or '').strip() else {}
        except (ValueError, IndexError):
            data = {}
        if r.returncode == 10 or data.get('code') == 'already_done':
            raise TaskError('Tâche déjà terminée.')
        if r.returncode != 0 or not data.get('ok'):
            raise TaskError('Arrêt refusé (%s)' % one_line(r.stderr or r.stdout or data.get('error') or 'sans message', 160))
        return data

    def stop(self, task):
        link = self._link(task)
        card, _, _ = self._card(link['board'], task)
        if card is None:
            raise TaskError('Carte introuvable.')
        if card['status'] == 'done':
            raise TaskError('Tâche déjà terminée.')
        with self.be._lock, self.be._db() as c:
            c.execute('update bg_tasks set stopped=1 where task=?', (task,))
        try:
            res = self._atomic_stop(link['board'], task, 'Arrêtée par Thibaud depuis le chat')
        except TaskError:
            with self.be._lock, self.be._db() as c:
                c.execute('update bg_tasks set stopped=0 where task=?', (task,))
            raise
        killed = res.get('killed') or {}
        return {'ok': True, 'task': task, 'state': 'stopped',
                'worker_pids_killed': killed.get('targets', []), 'verified_dead': bool(res.get('verified_dead')),
                'status': res.get('status')}

    # -- contexte de l'agent ------------------------------------------------
    def instructions(self, script):
        return AGENT_INSTRUCTIONS.format(script=script)

    def agent_context(self):
        """Tâches ouvertes en tête du prochain message : même vérité que le chat et l'onglet (état simple + raison)."""
        open_ = [t for t in self.snapshot()['tasks'] if t['state'] in OPEN_STATES]
        if not open_:
            return ''
        lines = []
        for t in open_[:OPEN_CAP]:
            line = '- %s · %s · %s' % (t['task'], t['title'], t['label'])
            if t.get('detail'):
                line += ' · ' + t['detail']
            if t['state'] == 'waiting':
                line += ' (jamais débloquée par le chat)'
            lines.append(line)
        return '[Tâches de fond ouvertes]\n' + '\n'.join(lines) + '\n\n'

    # -- jalons utiles dans le fil d'origine ---------------------------------
    def _milestone_state(self, task):
        with self.be._db() as c:
            row = c.execute('select * from bg_milestones where task=?', (task,)).fetchone()
        return dict(row) if row else None

    def _milestone_save(self, task, **fields):
        with self.be._lock, self.be._db() as c:
            if not c.execute('select 1 from bg_milestones where task=?', (task,)).fetchone():
                c.execute('insert into bg_milestones(task) values(?)', (task,))
            cols = ', '.join('%s=?' % k for k in fields)
            c.execute('update bg_milestones set %s where task=?' % cols, (*fields.values(), task))

    def _new_milestones(self, link, st, now):
        """Jalons VÉRIFIÉS nouveaux depuis la dernière observation, relus dans le Kanban uniquement :
        preuve MC_PROOF_V1, étape cochée du plan, changement de piste, clôture refusée, pause, reprise, arrêt.
        Première observation (st None) : pose la référence sans rien annoncer (aucun rejeu de l'historique).
        Renvoie (items, champs d'état, flush) ; un jalon n'est jamais inventé ni déduit d'un silence."""
        task, board = link['task'], link.get('board') or BOARD
        path = self.kanban_path(board)
        card, _, _ = self._card(board, task)
        if card is None or not path:
            return [], None, False
        first = st is None
        with _ro(path) as c:
            c.row_factory = sqlite3.Row
            top = c.execute('select coalesce(max(id),0) from task_events where task_id=?', (task,)).fetchone()[0]
            rows = c.execute('select id, kind, payload, created_at from task_events where task_id=? and id>? '
                             'and kind in (%s) order by id' % ','.join('?' * len(MILESTONE_EVENTS)),
                             (task, top if first else st['event_id'], *MILESTONE_EVENTS)).fetchall()
            proofs = c.execute('select id, body, created_at from task_comments where task_id=? and body like ? order by id',
                               (task, PROOF_MARK + '%')).fetchall()
            # Nature du blocage qui précédait une reprise (utile quand la carte vient d'une attente « À toi »).
            blocs = {}
            for b in c.execute("select id, payload from task_events where task_id=? and kind='blocked'", (task,)):
                try:
                    bp = json.loads(b['payload'] or '{}')
                except ValueError:
                    bp = {}
                blocs[int(b['id'])] = str((bp or {}).get('kind') or '') if isinstance(bp, dict) else ''
        proof_before = (max([p['id'] for p in proofs]) if proofs else 0) if first else int(st['proof_id'] or 0)
        prog = card.get('progress') or {}
        steps = prog.get('steps') or []
        seen_steps = set(json.loads(st['steps_done'] or '[]')) if st else {step_key(s.get('label')) for s in steps if s.get('done')}
        first_result = bool(st['first_result']) if st else (any(s.get('done') for s in steps) or bool(proof_before))
        items, proof_steps = [], set()
        for p in proofs:
            if p['id'] <= proof_before:
                continue
            proof = parse_proof(p['body'])
            constat = plain_sentence(proof['text'], 110) if proof and proof['text'] else ''
            if not constat:
                continue
            if proof.get('step'):
                proof_steps.add(proof['step'])
            if first_result:
                items.append({'key': 'preuve:%d' % p['id'], 'icon': '📊', 'state': 'running', 'phrase': constat,
                              'at': p['created_at']})
            else:
                items.append({'key': 'preuve:%d' % p['id'], 'icon': '🟢', 'state': 'running', 'next': True,
                              'phrase': 'Premier résultat : ' + constat, 'at': p['created_at']})
                first_result = True
        new_steps = []
        for i, s in enumerate(steps):
            if not s.get('done'):
                continue
            key = step_key(s.get('label'))
            if key in seen_steps:
                continue
            seen_steps.add(key)
            if (i + 1) in proof_steps:   # la preuve de cette étape porte déjà le constat
                continue
            new_steps.append((i, s))
        for i, s in new_steps:
            label = plain_sentence(s.get('label'), 90)
            if not label:
                continue
            if first_result:
                phrase, icon = 'Étape %d sur %d validée : %s' % (i + 1, len(steps), label), '📊'
            else:
                phrase, icon, first_result = 'Premier résultat : ' + label, '🟢', True
            items.append({'key': 'etape:' + step_key(s.get('label')), 'icon': icon,
                          'state': 'running', 'next': True, 'phrase': phrase, 'at': prog.get('updated_at') or now})
        plan_sig = hashlib.sha1(json.dumps([[(s.get('label') or ''), bool(s.get('done'))] for s in steps]
                                            + [prog.get('next') or ''], ensure_ascii=False).encode()).hexdigest()[:16] if steps else ''
        planned = plain_sentence(prog.get('next'), 90)
        if (st is not None and not items and plan_sig and plan_sig != (st['plan_sig'] or '')
                and planned and planned != (st['next_seen'] or '') and not planned.lower().startswith('termin')):
            items.append({'key': 'piste:' + step_key(planned), 'icon': '🔧', 'state': 'running',
                          'phrase': 'Nouvelle piste : ' + planned, 'at': prog.get('updated_at') or now})
        paused, flush, event_id = (bool(st['paused']) if st else False), False, (int(st['event_id']) if st else int(top))
        for ev in rows:
            kind, ts = ev['kind'], ev['created_at']
            event_id = max(event_id, int(ev['id']))
            try:
                payload = json.loads(ev['payload'] or '{}')
            except ValueError:
                payload = {}
            payload = payload if isinstance(payload, dict) else {}
            if kind == 'completion_blocked_plan':
                phrase = refusal_phrase({'remaining': payload.get('remaining') or [], 'code': payload.get('code')})
                phrase = phrase[:1].upper() + phrase[1:] + '.'
                items.append({'key': 'refus:%d' % ev['id'], 'icon': '⚠️', 'state': 'blocked', 'phrase': phrase, 'at': ts})
            elif kind == 'blocked':
                paused = True
                bkind, reason = str(payload.get('kind') or ''), str(payload.get('reason') or '')
                if STOPPED_BY_HUMAN_RE.search(reason):
                    items.append({'key': 'bloc:%d' % ev['id'], 'icon': '⏹', 'state': 'stopped', 'phrase': 'Arrêtée.', 'at': ts})
                elif bkind == 'needs_input' and atoi.decision_ouverte(task, board):
                    items.append({'key': 'bloc:%d' % ev['id'], 'icon': '👉', 'state': 'waiting', 'at': ts,
                                  'phrase': 'En attente de ta réponse dans l’onglet À toi.'})
                else:
                    items.append({'key': 'bloc:%d' % ev['id'], 'icon': '⛔', 'state': 'blocked', 'at': ts,
                                  'phrase': 'En pause : ' + pause_reason({'block_kind': bkind}, reason)})
            elif kind == 'scheduled':
                paused = True
                until = payload.get('scheduled_until')
                phrase = ('En pause jusqu’à %s.' % hms(until)) if isinstance(until, (int, float)) and until else 'En pause, reprise plus tard.'
                items.append({'key': 'pause:%d' % ev['id'], 'icon': '⏸️', 'state': 'waiting', 'phrase': phrase, 'at': ts})
            elif kind in ('unblocked', 'claimed'):
                if paused:
                    # La suite n'est annoncée que si le plan a été réécrit APRÈS la reprise et ne décrit pas
                    # l'attente « À toi » qui vient d'être résolue (sinon : « Reprise : En attente de ta réponse… »).
                    plan_ts = prog.get('updated_at')
                    suite = (planned if (planned and not planned.lower().startswith('termin')
                                         and isinstance(plan_ts, (int, float)) and plan_ts > ts
                                         and not ATTENTE_SUITE_RE.search(planned)) else '')
                    avant = [i for i in blocs if i < int(ev['id'])]
                    if avant and blocs[max(avant)] == 'needs_input':
                        phrase = 'Reprise après ta réponse dans À toi' + (' : ' + suite if suite else '.')
                    else:
                        phrase = 'Reprise' + (' : ' + suite if suite else '.')
                    items.append({'key': 'reprise:%d' % ev['id'], 'icon': '▶️', 'state': 'running', 'at': ts,
                                  'phrase': phrase})
                paused = False
            elif kind == 'completed':
                flush = True
        if any(it['state'] in ('blocked', 'waiting', 'stopped') for it in items):
            flush = True   # une pause ou une attente n'attend pas le calme : elle part tout de suite
        upd = {'plan_sig': plan_sig, 'steps_done': json.dumps(sorted(seen_steps)), 'next_seen': planned,
               'proof_id': max([p['id'] for p in proofs] + [proof_before]), 'event_id': event_id,
               'paused': 1 if paused else 0, 'first_result': 1 if first_result else 0, 'updated': now}
        return items, upd, flush

    def _milestone_notice(self, link, card, items):
        """Un message court pour une rafale : une phrase par jalon, le titre une fois, jamais de question."""
        task = link['task']
        title = short_title(link.get('title') or (card or {}).get('title') or task, TITLE_MAX)
        head = items[-1]   # l'icône de tête suit le fait le plus récent (une pause n'est jamais masquée par une étape)
        shown, hidden = items, 0
        if len(items) > BULLETS_MAX:   # rafale longue : les constats d'abord, le reste en une ligne
            proofs = [it for it in items if str(it.get('key', '')).startswith('preuve')][:BULLETS_MAX - 1]
            keep = {id(it) for it in proofs}
            rest = [it for it in items if id(it) not in keep]
            for it in (rest[-(BULLETS_MAX - len(proofs)):] if len(proofs) < BULLETS_MAX else []):
                keep.add(id(it))
            shown = [it for it in items if id(it) in keep]
            hidden = len(items) - len(shown)
        if len(shown) == 1 and not hidden:
            text = '%s **%s** — %s' % (head['icon'], title, shown[0]['phrase'])
        else:
            lines = ['• … %d jalon%s plus tôt' % (hidden, 's' if hidden > 1 else '')] if hidden else []
            text = '%s **%s**\n' % (head['icon'], title) + '\n'.join(lines + ['• ' + it['phrase'] for it in shown])
        planned = plain_sentence(((card or {}).get('progress') or {}).get('next'), 90)
        if (any(it.get('next') for it in items) and planned and not planned.lower().startswith('termin')
                and not ATTENTE_SUITE_RE.search(planned)
                and not any(planned.lower() in it['phrase'].lower() for it in items)):
            text += '\nSuite : ' + planned
        last = items[-1]
        return {'source': 'jalon:%s:%s' % (task, hashlib.sha1('|'.join(it['key'] for it in items).encode()).hexdigest()[:16]),
                'conv': link.get('conv'), 'seen': 1, 'kind': 'jalon', 'text': text, 'state': last['state'],
                'ref': {'type': 'kanban', 'task': task, 'board': link.get('board') or BOARD, 'title': title,
                        'state': last['state'], 'jalon': str(last.get('key') or '').split(':')[0], 'at': last.get('at')}}

    def _milestones(self, now):
        """Poste les jalons dus, groupés par rafale (calme de GROUP_S, au plus GROUP_MAX_S), dans le fil d'origine."""
        posted = 0
        with self.be._db() as c:
            links = [dict(l) for l in self._links(c)]
        for link in links:
            if link.get('stopped'):
                continue
            st = self._milestone_state(link['task'])
            new, upd, flush = self._new_milestones(link, st, now)
            if upd is None:
                continue
            bag = {}
            if st and st.get('pending'):
                try:
                    bag = json.loads(st['pending']) or {}
                except ValueError:
                    bag = {}
            items = bag.get('items') or []
            since_ts, last_ts = float(bag.get('since') or 0), float(bag.get('last') or 0)
            if new:
                items = items + new
                since_ts, last_ts = (since_ts or now), now
            if not items:
                upd['pending'] = None
                self._milestone_save(link['task'], **upd)
                continue
            if not (flush or (now - last_ts) >= GROUP_S or (now - since_ts) >= GROUP_MAX_S):
                upd['pending'] = json.dumps({'items': items, 'since': since_ts, 'last': last_ts}, ensure_ascii=False)
                self._milestone_save(link['task'], **upd)
                continue
            card, _, _ = self._card(link['board'], link['task'])
            notice = self._milestone_notice(link, card, items)
            posted += self.be.commit_feed([notice], {})
            upd['pending'] = None
            self._milestone_save(link['task'], **upd)
        return posted

    # -- point d'étape coût -------------------------------------------------
    def tick(self, now=None):
        """Une passe : points d'étape de coût des tâches en cours, puis jalons utiles dans le fil d'origine.
        Renvoie le nombre de messages postés."""
        now = time.time() if now is None else float(now)
        thr = self.threshold()
        posted = 0
        with self.be._db() as c:
            links = self._links(c)
        for link in links:
            if link['stopped']:
                continue
            card, _, _ = self._card(link['board'], link['task'])
            if not card or card.get('status') != 'running':
                continue
            cost = self.cost(link['board'], link['task'])
            step = int(cost // thr)
            if step <= link['cost_step']:
                continue
            steps, comments = self._steps(link['board'], link['task'], limit=6)
            partial = [x['text'] for x in comments[-2:]] + [s['text'] for s in steps if s['text'].startswith('Point')][-2:]
            title = one_line(link['title'], 100)
            text = '**💰 Point d’étape** · %s (`%s`)\n%.2f $ dépensés (seuil %.2f $ par palier). ' % (title, link['task'], cost, thr)
            text += ('Résultats partiels : ' + ' · '.join(partial)) if partial else 'Pas encore de résultat partiel écrit.'
            text += '\nLa tâche continue ; **Stop** pour l’arrêter, **Continuer** pour ne rien changer (prochain point à %.2f $).' % ((step + 1) * thr)
            notice = {'source': 'cost:%s:%d' % (link['task'], step), 'text': text, 'state': 'waiting',
                      'ref': {'type': 'checkpoint', 'task': link['task'], 'board': link['board'], 'title': title,
                              'state': 'waiting', 'cost': cost}}
            with self.be._lock, self.be._db() as c:
                c.execute('update bg_tasks set cost_step=? where task=?', (step, link['task']))
            posted += self.be.commit_feed([notice], {})
        return posted + self._milestones(now)
