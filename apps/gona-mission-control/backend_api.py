"""Transport stdlib vers l'API locale Hermes ; non encore branché au serveur MC.

Le fichier de clé n'est lu qu'au moment d'une requête. Aucune URL contenant un
secret, corps de réponse d'erreur ou exception réseau n'est exposée à l'UI.
"""
import base64
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

import report_summary
import report_local_summary

# Autorisations (fichiers protégés, commandes dangereuses) : Hermes émet « approval.request » sur le flux du tour.
# Le chat affiche la demande, l'annonce à voix haute et répond. Sans réponse en délai court, l'action est REFUSÉE
# (jamais approuvée à la place de Thibaud) et le tour continue : le fil n'est plus bloqué 1000 s.
APPROVAL_CHOICES = ('once', 'deny', 'session', 'always')
APPROVAL_DEFAULT_WAIT_S = 60.0


def approval_wait_s():
    """Délai d'attente d'une réponse humaine, lu à l'appel (testable par MC_APPROVAL_WAIT_S)."""
    try:
        return max(0.2, float(os.environ.get('MC_APPROVAL_WAIT_S', APPROVAL_DEFAULT_WAIT_S)))
    except (TypeError, ValueError):
        return APPROVAL_DEFAULT_WAIT_S


def choice_label(choice):
    return {'once': 'autorisé une fois', 'deny': 'refusé', 'session': 'autorisé pour la session',
            'always': 'toujours autorisé'}.get(choice, str(choice))


INTERRUPT_NOTICE_WORDS = ('interrupted', 'interrompu', 'interrump', 'unterbrochen', 'прерван', 'перерван')


def is_interrupt_notice(text):
    """Texte d'un tour annulé avant traitement (« /stop récent ») : jamais une réponse de GONA.

    Cas réel 21/12/2026 : un barge-in du Live a arrêté le tour pendant le rappel Hindsight (api_calls=0) ; Hermes a
    rendu « ⚠️ Your message was interrupted before processing started (likely by a recent /stop)… », que le fil
    affichait comme la réponse. On le remplace par un état neutre en français."""
    t = ' '.join(str(text or '').replace('⚠️', ' ').replace('⚠', ' ').split()).lower()
    if not t:
        return False
    if t.startswith('your request was not processed'):
        return True
    return '/stop' in t and any(w in t for w in INTERRUPT_NOTICE_WORDS)


LOST_TURN_S = 300.0   # message sans réponse et sans tour vivant : tour mort (filet, 5 min)


def lost_turn_delay_s():
    """Délai du filet « tour mort », lu à l'appel (testable par MC_LOST_TURN_S)."""
    try:
        return max(1.0, float(os.environ.get('MC_LOST_TURN_S', LOST_TURN_S)))
    except (TypeError, ValueError):
        return LOST_TURN_S


def is_lost_demand_notice(text):
    """Texte rendu par Hermes quand le tour s'est arrêté avant traitement : jamais une réponse de GONA.

    Cas réel 30/12/2026 (chat.db message 3931) : « Operation interrupted: waiting for model response (4.1s elapsed). »
    après 134,8 s et 28 appels API ; réponse du moteur : « Your request was not processed. Send it again… ».
    Un barge-in ou un /stop explicite (« Your message was interrupted … /stop ») n'est PAS un tour en échec."""
    t = ' '.join(str(text or '').replace('⚠️', ' ').replace('⚠', ' ').split()).lower()
    if not t:
        return False
    if 'request was not processed' in t:
        return True
    if t.startswith('operation interrupted') or 'operation interrupted:' in t:
        return True
    return 'waiting for model response' in t


LOST_DEMAND_TEXT = ('Ta demande n’a pas été traitée : le tour s’est arrêté avant que je puisse répondre. '
                    'Rien n’est perdu : une carte de suivi la reprend.')
LOST_DEMAND_NO_CARD = ('Ta demande n’a pas été traitée : le tour s’est arrêté avant que je puisse répondre. '
                       'Renvoie-la quand tu veux, ou demande-moi de la reprendre.')


def _extrait(text, limit=120):
    t = ' '.join(str(text or '').split())
    return t if len(t) <= limit else t[:limit - 1].rstrip() + '…'


def lost_demand_notice(sub_text, card_id=None):
    """Alerte visible dans le fil : la demande n'a pas été traitée, avec le texte d'origine cité."""
    return ('**⚠️ Demande non traitée** · « %s » : le tour s’est arrêté avant de répondre. %s'
            % (_extrait(sub_text), 'Une carte de suivi la reprend.' if card_id else 'Message à renvoyer.'))


def lost_demand_card_text(sub_text, conv, submission, when, why=''):
    """Titre et corps de la carte de suivi (board gona) : le message d'origine, rien d'inventé."""
    t = ' '.join(str(sub_text or '').split())
    titre = 'Demande du chat non traitée — ' + (_extrait(t, 60) or 'message vide')
    origine = str(sub_text or '').strip().replace('\n', '\n> ')
    corps = ('Thibaud a envoyé cette demande dans le chat Mission Control le %s et elle n’a pas été traitée : '
             'le tour s’est arrêté avant de répondre. Rien ne doit disparaître.\n\n'
             '**Message d’origine**\n\n> %s\n\n'
             '**Repères**\n- conversation : %s\n- message : %s\n- arrêt : %s\n\n'
             '**À faire**\n- Vérifie d’abord qu’une autre carte ne couvre pas déjà cette demande (même lien ou même texte).\n'
             '- Sinon traite la demande comme un message de chat normal et rends un compte rendu court.\n'
             '- Toute décision pour Thibaud va dans l’onglet « À toi ».\n'
             % (when, origine, conv, submission, why or 'tour en échec'))
    return titre, corps


def lost_demand_ref(card_id):
    """Rattachement de l'alerte : `state` jamais 'done'/'failed' (ce n'est pas un compte rendu, il reste dans le fil)."""
    return ({'type': 'kanban', 'board': 'gona', 'task': card_id, 'state': 'lost'} if card_id
            else {'type': 'lost', 'state': 'lost'})


def write_lost_demand_trace(c, sub, text, conv, created, why, now, card=None, alert_conv=None):
    """Alerte (notice `demande_perdue`) + carte de suivi pour UN message perdu ; jamais deux fois.

    `c` : connexion sqlite sur chat.db (messages, submissions). Renvoie (carte, texte de l'alerte, ajoutée).
    Idempotent par message : source `perdue:<submission>` (index unique) + clé d'idempotence Kanban."""
    deja = c.execute('select ref from messages where source=?', ('perdue:' + sub,)).fetchone()
    if deja is not None:
        try:
            card_id = (json.loads(deja['ref'] or '{}') or {}).get('task')
        except ValueError:
            card_id = None
        return card_id, None, False
    card_id = None
    if card is not None:
        when = time.strftime('%d/%m/%Y à %H:%M', time.localtime(created or now))
        titre, corps = lost_demand_card_text(text, conv, sub, when, why)
        try:
            card_id = card(titre, corps, 'mc-demande-perdue-' + sub)
        except Exception:
            card_id = None
    notice_txt = lost_demand_notice(text, card_id)
    cur = c.execute('insert or ignore into messages(conv,role,text,ts,source,kind,ref,seen,submission) '
                    'values(?,?,?,?,?,?,?,0,?)',
                    (alert_conv or conv, 'notice', notice_txt, now, 'perdue:' + sub, 'demande_perdue',
                     json.dumps(lost_demand_ref(card_id), ensure_ascii=False), sub))
    return card_id, notice_txt, bool(cur.rowcount)


def repair_lost_demand(db_path, submission, alert_conv=None, card=None, now=None):
    """Rattrapage d'un message déjà conclu par un avis d'échec avant le filet (cas réel 30/12 3930/3931).

    Remplace la notice anglaise du fil par la phrase française, poste l'alerte dans `alert_conv` (défaut : la
    conversation du message) et crée la carte de suivi. Idempotent. Renvoie {'ok', 'carte', 'alerte', 'ajoute'}."""
    now = time.time() if now is None else float(now)
    c = sqlite3.connect(str(db_path), timeout=10)
    c.row_factory = sqlite3.Row
    try:
        row = c.execute('select submission, conv, text, created from submissions where submission=?', (submission,)).fetchone()
        if row is None:
            raise ValueError('Message introuvable')
        card_id, notice_txt, added = write_lost_demand_trace(c, submission, row['text'], row['conv'], row['created'],
                                                             'tour arrêté avant réponse', now, card, alert_conv)
        if added:
            texte = LOST_DEMAND_TEXT if card_id else LOST_DEMAND_NO_CARD
            ids = [r['id'] for r in c.execute("select id from messages where submission=? and role='assistant' order by id",
                                              (submission,))]
            for i in ids:
                c.execute('update messages set text=? where id=?', (texte, i))
            if not ids:
                c.execute('insert into messages(conv,role,text,ts,submission) values(?,?,?,?,?)',
                          (row['conv'], 'assistant', texte, now, submission))
            c.commit()
        return {'ok': True, 'carte': card_id, 'alerte': notice_txt, 'ajoute': added}
    finally:
        c.close()


def prompt_from_event(ev):
    """Événement `approval.request` d'un tour Hermes → prompt affichable (même contrat que gateway_live._prompt).

    Aucune donnée hors du strict nécessaire : description et commande déjà expurgées par Hermes, longueurs bornées.
    Retourne None si l'événement n'est pas une demande d'autorisation exploitable (sans request_id, impossible d'y répondre).
    """
    if not isinstance(ev, dict) or ev.get('event') != 'approval.request':
        return None
    rid = ev.get('request_id')
    if not isinstance(rid, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,120}', rid):
        return None
    text = lambda v, n: ' '.join(str(v or '').split())[:n]
    choices = [c for c in (ev.get('choices') or []) if c in APPROVAL_CHOICES] if isinstance(ev.get('choices'), list) else []
    if not choices:
        choices = ['once', 'deny']
    return {'kind': 'approval', 'prompt_id': rid, 'description': text(ev.get('description'), 400),
            'command': text(ev.get('command'), 600), 'choices': choices,
            'timeout_s': round(approval_wait_s(), 1)}


COMPTA_VOCAL_INSTRUCTIONS = (
    "Devis à la voix (onglet Compta). Si Thibaud demande un devis (« prépare-moi un devis de 300 euros pour <prestation> chez <client> »), "
    "structure la phrase puis lance : python3 {script} devis-vocal <lab3d|arpagona> --client \"<nom>\" --montant <nombre> --prestation \"<texte>\" "
    "--phrase \"<phrase de Thibaud>\". Entité : LAB3D = impression 3D, prototypes, scan, Etsy ; ARPAGONA = conseil IA, agents, formation ; si ce n'est pas clair, demande. "
    "N'invente ni client, ni prix, ni délai. Lis le champ \"statut\" de la réponse JSON : « question » → pose exactement la question du champ \"message\" "
    "(client absent, homonyme, montant ou prestation manquant), puis relance avec --client-id <id> ou --nouveau-client \"<nom complet>\" --type pro|particulier, "
    "seulement après sa réponse ; « brouillon_pret » → dis en 2 phrases le contenu (champ \"a_dit\"), les hypothèses, ce qui manque, et que le devis est affiché dans "
    "Compta › « Devis préparés par GONA ». Corrections parlées (« mets 350 », « ajoute un déplacement à 40 », « 10 % de remise », « délai deux semaines », « change de client ») : "
    "python3 {script} devis-corriger <entité> <id> avec --montant, --prestation, --quantite, --remise-pct, --ajouter \"désignation:quantité:prix\", --supprimer-ligne, "
    "--delai, --validite-jours, --client ; relis les modifications annoncées. « Annule ce devis » → devis-annuler. "
    "Tu ne valides JAMAIS et tu n'envoies JAMAIS un devis : la validation est un bouton réservé à Thibaud (l'outil la refuse). Si Thibaud dit « valide », "
    "réponds qu'il confirme en appuyant sur « Valider » dans l'onglet Compta (le devis y est prêt), et que l'envoi au client reste fait par lui. "
    "Données de démonstration : ajoute --demo."
)


class HermesError(RuntimeError):
    """Erreur présentable sans divulguer les paramètres de connexion."""


class HermesClient:
    def __init__(self, base_url, key_file=None, timeout=10, stream_timeout=600):
        self.base_url = base_url.rstrip('/')
        self.key_file = Path(key_file) if key_file else None
        self.timeout = timeout
        self.stream_timeout = stream_timeout

    @staticmethod
    def _run_path(run_id):
        if not isinstance(run_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,200}', run_id):
            raise HermesError('Identifiant du tour invalide')
        return '/v1/runs/' + run_id

    def _request(self, method, path, body=None, headers=None, timeout=None):
        try:
            key = self.key_file.read_text(encoding='utf-8').strip() if self.key_file else ''
        except (OSError, UnicodeError):
            raise HermesError('Clé du moteur inaccessible') from None
        request_headers = dict(headers or {})
        if key:
            request_headers['Authorization'] = 'Bearer ' + key
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode('utf-8')
            request_headers['Content-Type'] = 'application/json'
        req = urllib.request.Request(self.base_url + path, data=data, headers=request_headers, method=method)
        try:
            return urllib.request.urlopen(req, timeout=timeout or self.timeout)
        except urllib.error.HTTPError as exc:
            raise HermesError('Moteur : HTTP ' + str(exc.code)) from None
        except (urllib.error.URLError, OSError, ValueError):
            raise HermesError('Moteur injoignable') from None

    def _json(self, method, path, body=None, headers=None):
        try:
            with self._request(method, path, body, headers) as resp:
                obj = json.load(resp)
        except (ValueError, UnicodeError, OSError):
            raise HermesError('Réponse du moteur illisible') from None
        if not isinstance(obj, dict):
            raise HermesError('Réponse du moteur illisible')
        return obj

    def start_run(self, text, session_id, idempotency_key, instructions=None, model=None, provider=None, reasoning=None):
        body = {'input': text, 'session_id': session_id}
        if model:
            body['model'] = model
            if provider:
                body['provider'] = provider
        if reasoning:
            body['model_options'] = {'reasoning': ({'enabled': False} if reasoning == 'none' else {'enabled': True, 'effort': reasoning})}
        if instructions:
            body['instructions'] = instructions
        result = self._json('POST', '/v1/runs', body, {'Idempotency-Key': idempotency_key})
        run_id = result.get('run_id')
        self._run_path(run_id)
        return run_id

    def status(self, run_id):
        return self._json('GET', self._run_path(run_id))

    def stop(self, run_id):
        return self._json('POST', self._run_path(run_id) + '/stop', {})

    def steer(self, run_id, text):
        """Message ajouté au tour en cours (comme un message Telegram envoyé pendant que l'agent travaille)."""
        return self._json('POST', self._run_path(run_id) + '/steer', {'input': text})

    def approval(self, run_id, request_id, choice):
        """Répond à une demande d'autorisation du tour (once, deny, session, always). HermesError si refusée/expirée."""
        if choice not in APPROVAL_CHOICES:
            raise HermesError('Choix d’autorisation invalide')
        body = {'choice': choice}
        if request_id:
            body['request_id'] = request_id
        return self._json('POST', self._run_path(run_id) + '/approval', body)

    def events(self, run_id):
        """Lit les champs data SSE JSON ; le serveur ferme le flux en fin de tour."""
        path = self._run_path(run_id) + '/events'
        try:
            with self._request('GET', path, timeout=self.stream_timeout) as resp:
                data = []
                for raw in resp:
                    line = raw.decode('utf-8', 'replace').rstrip('\r\n')
                    if not line:
                        if data:
                            try:
                                item = json.loads('\n'.join(data))
                            except ValueError:
                                item = None
                            if isinstance(item, dict):
                                yield item
                            data = []
                    elif line.startswith('data:'):
                        data.append(line[5:].lstrip(' '))
        except (OSError, urllib.error.URLError):
            raise HermesError('Flux du moteur interrompu') from None


# ---------------------------------------------------------------------------
# Backend « api » : même contrat que le relais Telegram (channels/messages/send/reply/stream/command),
# sans Telegram. Conversation persistante en SQLite, tours exécutés par l'API locale de Hermes.
# ---------------------------------------------------------------------------
import queue
import secrets
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime

import live_voice
import reports
import session_rotation

SCHEMA = """
create table if not exists conversations(id text primary key, hermes_session text not null, title text, created real, active integer default 0);
create table if not exists messages(id integer primary key autoincrement, conv text not null, role text not null, text text not null, ts real not null, submission text);
create table if not exists submissions(submission text primary key, conv text not null, text text not null, created real not null,
  state text not null default 'queued', run_id text);
create table if not exists settings(k text primary key, v text not null);
create index if not exists msg_conv on messages(conv, id);
create table if not exists rotations(conv text primary key, parent text not null, reason text not null,
  handoff text, sent integer not null default 0, created real not null);
create table if not exists feed_cursors(k text primary key, v text not null);
"""
# Colonnes ajoutées après coup (fil vivant) : source = clé unique d'un compte rendu de fond (anti-doublon),
# kind/ref = nature et rattachement (carte, délégation, tâche planifiée), seen = déjà montré à l'agent.
MESSAGE_COLUMNS = (('source', 'text'), ('kind', 'text'), ('ref', 'text'), ('seen', 'integer default 1'))
# origin = interface d'où vient le message (mc = Mission Control, tg = DM Telegram synchronisé) ; le fil reste unique.
SUBMISSION_COLUMNS = (('origin', "text default 'mc'"), ('live', 'integer not null default 0'), ('reply_report', 'text'))
MAX_NOTICES_TO_AGENT = 12
MAX_REPORTS_TO_AGENT = 3
REPORT_KINDS = ('kanban', 'delegation', 'cron')   # provenance des notices rangées dans l'onglet Comptes rendus
REPORT_TYPES = ('brief', 'cron', 'cron_alert', 'kanban', 'delegation')
REPORT_PAGE_SIZE = 10        # Comptes rendus : 10 entrées par page, limitation dès la source
REPORT_MAX_PAGES = 2         # deux pages au plus (20 entrées) : jamais de troisième page
REPORT_TEXT_PREFIX = 48      # début du texte conservé dans l'index léger : assez pour reconnaître EMPTY_PREFIX


def _report_cursor_encode(ts, key, page=2):
    raw = json.dumps({'p': page, 't': ts, 'k': key}, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    return base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')


def _report_cursor_decode(value):
    """Curseur de la seconde page : {'p', 't', 'k'} ou None si illisible (aucune donnée devinée)."""
    try:
        raw = base64.urlsafe_b64decode(str(value) + '=' * (-len(str(value)) % 4))
        obj = json.loads(raw.decode('utf-8'))
        return {'p': int(obj['p']), 't': float(obj['t']), 'k': str(obj['k'])}
    except Exception:
        return None


def is_report_notice(kind, ref):
    """Une notice du fil vivant est un compte rendu (onglet dédié) selon sa PROVENANCE : carte terminée/échouée,
    délégation, tâche planifiée. Les cartes qui attendent Thibaud (waiting/blocked), les points d'étape de coût et
    tout message humain restent dans la conversation."""
    if kind not in REPORT_KINDS:
        return False
    if kind == 'kanban':
        try:
            state = (json.loads(ref or '{}') if isinstance(ref, str) else ref or {}).get('state')
        except ValueError:
            return False
        return state in ('done', 'failed')
    return True
HELP_TEXT = ('Commandes : /new (nouvelle conversation), /stop (interrompre le tour en cours), /status (état), '
             '/goal <objectif> (objectif poursuivi tour après tour ; /goal pause, resume ou clear), '
             '/seuil (point d\'étape de coût des tâches), /help. /model, /reasoning et /restart se règlent côté serveur de cette instance.')
# /goal : sous-commandes acceptées ici. gate/wait/draft sont refusées (gate exécute une commande shell,
# draft appelle un modèle auxiliaire) ; un objectif qui commence par un mot de contrôle s'écrit « /goal -- texte ».
GOAL_CONTROL = frozenset({'status', 'show', 'pause', 'resume', 'continue', 'unpause', 'clear', 'stop', 'done', '--'})
GOAL_REFUSED = frozenset({'gate', 'wait', 'draft', 'add', 'remove', 'subgoals'})


def goal_error(code):
    """Code d'erreur borné de goal_rpc -> phrase claire pour Thibaud."""
    code = str(code or '')
    if code == 'gateway_unavailable':
        return 'Passerelle Hermes injoignable ; réessaie dans un instant.'
    if code == 'timeout':
        return 'Hermes n’a pas répondu à temps ; réessaie.'
    if code.startswith('goal_error:'):
        return 'Hermes a refusé : ' + code.split(':', 1)[1].strip()
    if 'not_found' in code:
        return 'Session Hermes pas encore ouverte ; envoie d’abord un message puis réessaie.'
    return 'Hermes a refusé la commande (%s).' % (code or 'inconnu')


class ApiBackend:
    def __init__(self, db_path, client, profile_name='gpt5'):
        self.client = client
        self.profile = profile_name
        self.db_path = str(db_path)
        self.lister = None    # (sid, texte) -> réponse « /model » sans argument (liste des fournisseurs)
        self.resolver = None  # (nom, fournisseur) -> (modèle, fournisseur) : alias de modèles
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._subs = {}      # conv -> [queue.Queue]
        self._live = {}      # conv -> {'running': bool, 'text': str, 'run_id': str|None}
        self._workers = {}   # conv -> queue.Queue de submissions
        self._rt_pending = {}      # conv -> échanges vocaux directs (Live rapide) à rappeler à Hermes au prochain tour
        self._prompts = {}         # conv -> {prompt_id: {'prompt': …, 'run_id': …, 'sub': …}} autorisations en attente
        self._prompt_timers = {}   # (conv, prompt_id) -> threading.Timer (refus automatique sans réponse)
        self._prompt_notes = {}    # (conv, prompt_id) -> {'text', 'auto'} : ce qu'il faut afficher quand la demande se résout
        self.relances = None  # relances.Relances (relances de devis, signal spontané), posé par le serveur
        self.card_reader = None   # callable (board, tâche) -> compte rendu lu en direct (feed.card_report), posé par le serveur
        self.kanban_failure_reader: Callable[[str | None, dict, str], str | None] | None = None
        self.lost_card = None     # callable (titre, corps, clé) -> carte de suivi d'une demande perdue (board gona), posé par le serveur
        self.tasks = None    # tasks.TaskBoard (tâches de fond lancées depuis le chat), posé par le serveur
        self.goal = None     # goal_client.GoalClient (/goal natif Hermes), posé par le serveur
        self._goal_epoch = {}   # conv -> compteur : /stop ou /goal annulent une relance d'objectif en attente
        self._goal_last = {}    # conv -> dernier tour terminé, pour le juge d'objectif (evaluate_after_turn)
        self._goal_state = {}   # conv -> dernier état d'objectif connu (affichage sans appel réseau)
        self._goal_boot = {}    # conv -> objectif à poser dans Hermes après le premier tour (conversation sans session)
        self.script = ''     # chemin de mc_task.py donné à l'agent
        self.compta_script = ''   # chemin de mc_compta.py (devis à la voix) ; vide = pas de consigne
        self.mirror = None   # (kind, text, key, ref) -> miroir Telegram optionnel (telegram_sync) ; jamais bloquant
        with self._db() as c:
            c.executescript(SCHEMA)
            reports.init(c)
            have = {r['name'] for r in c.execute('pragma table_info(messages)')}
            for name, decl in MESSAGE_COLUMNS:
                if name not in have:
                    c.execute('alter table messages add column %s %s' % (name, decl))
            have = {r['name'] for r in c.execute('pragma table_info(submissions)')}
            for name, decl in SUBMISSION_COLUMNS:
                if name not in have:
                    c.execute('alter table submissions add column %s %s' % (name, decl))
            c.execute('create unique index if not exists msg_source on messages(source) where source is not null')
            if not c.execute('select 1 from conversations').fetchone():
                self._new_conv(c)
            # Reprise après redémarrage (25/11) : un tour déjà lancé chez Hermes est suivi jusqu'à sa réponse
            # (jamais relancé) ; un message pas encore transmis est remis en file (clé d'idempotence = submission).
            pending = c.execute("select submission, conv, state, run_id from submissions "
                                "where state in ('queued','running','steered') order by created").fetchall()
        for r in pending:
            if r['state'] == 'steered':
                self._set_state(r['submission'], 'done')
            elif r['state'] == 'running' and r['run_id']:
                self._enqueue(r['conv'], ('resume', r['submission'], r['run_id']))
            else:
                self._enqueue(r['conv'], ('run', r['submission'], None))

    # -- stockage -----------------------------------------------------------
    def _db(self):
        c = sqlite3.connect(self.db_path, timeout=10)
        c.row_factory = sqlite3.Row
        return closing_ctx(c)

    def _new_conv(self, c):
        cid = time.strftime('%Y%m%d_%H%M%S_') + secrets.token_hex(4)
        c.execute('update conversations set active=0')
        c.execute('insert into conversations(id,hermes_session,title,created,active) values(?,?,?,?,1)',
                  (cid, 'mc-' + secrets.token_hex(12), 'Conversation', time.time()))
        return cid

    def active_id(self):
        with self._db() as c:
            return c.execute('select id from conversations where active=1 order by created desc').fetchone()['id']

    def _conv(self, cid):
        with self._db() as c:
            r = c.execute('select * from conversations where id=?', (cid,)).fetchone()
        if r is None:
            raise ValueError('Session active requise ; actualiser le fil')
        return r

    # -- réglages persistants (modèle, raisonnement) : valables pour toutes les conversations
    def settings(self):
        with self._db() as c:
            return {r['k']: r['v'] for r in c.execute('select k,v from settings')}

    def _set(self, k, v):
        with self._lock, self._db() as c:
            if v:
                c.execute('insert into settings(k,v) values(?,?) on conflict(k) do update set v=excluded.v', (k, v))
            else:
                c.execute('delete from settings where k=?', (k,))

    # -- contrat lecture ------------------------------------------------------
    def channels(self):
        cid = self.active_id()
        with self._db() as c:
            n = c.execute('select count(*) n from messages where conv=?', (cid,)).fetchone()['n']
        return [{'profile': self.profile, 'session': cid, 'title': 'Conversation', 'count': n, 'chat_id': None}]

    def valid(self, sid):
        if not isinstance(sid, str) or sid != self.active_id():
            raise ValueError('Session active requise ; actualiser le fil')
        return sid

    def messages(self, sid):
        """Fil affiché : la conversation et ses ancêtres tournés automatiquement (fil continu)."""
        self._conv(sid)
        out = []
        with self._db() as c:
            cid, seen = sid, set()
            while cid and cid not in seen and len(out) < 200:
                seen.add(cid)
                rows = c.execute('select m.role,m.text,m.ts,m.kind,m.ref,m.submission,s.origin,s.reply_report from messages m left join submissions s on s.submission=m.submission where m.conv=? order by m.id', (cid,)).fetchall()
                out = [self._public(r, cid) for r in rows if not (r['role'] == 'notice' and is_report_notice(r['kind'], r['ref']))] + out
                link = c.execute('select parent from rotations where conv=?', (cid,)).fetchone()
                cid = link['parent'] if link else None
        return {'session': sid, 'profile': self.profile, 'messages': out[-200:]}

    @staticmethod
    def _public(r, cid):
        item = {'role': r['role'], 'text': r['text'], 'ts': r['ts'], 'conversation': cid}
        if r['role'] == 'user':
            item['submission'] = r['submission']
            if r['origin'] == 'tg':
                item['origin'] = 'telegram'
            if r['ref']:   # réponse ciblée à une tâche
                try:
                    item['ref'] = json.loads(r['ref'])
                except ValueError:
                    pass
            if r['reply_report']:   # réponse à un compte rendu : référence visible dans le fil
                try:
                    rr = json.loads(r['reply_report'])
                except ValueError:
                    rr = None
                if isinstance(rr, dict) and rr.get('key'):
                    item['reply_report'] = {'key': rr.get('key'), 'title': rr.get('title') or '',
                                            'date': rr.get('date') or ''}
        if r['role'] == 'notice':
            try:
                item['ref'] = json.loads(r['ref'] or '{}')
            except ValueError:
                item['ref'] = {}
            item['kind'] = r['kind'] or 'notice'
        return item

    def _maybe_rotate(self, c, sid):
        """Rotation paresseuse avant un envoi (mêmes règles que le plugin Hermes session-lifecycle)."""
        p = session_rotation.policy(None)
        if (self._goal_state.get(sid) or {}).get('status') in ('active', 'paused'):
            return sid, None   # un objectif vit dans sa session Hermes : pas de rotation tant qu'il existe
        if not p or (self._live.get(sid) or {}).get('running'):
            return sid, None
        if c.execute("select 1 from submissions where conv=? and state in ('queued','running')", (sid,)).fetchone():
            return sid, None
        last = c.execute('select max(ts) t from messages where conv=? and role!=\'notice\'', (sid,)).fetchone()['t']
        why = session_rotation.reason(p, datetime.fromtimestamp(last)) if last else None
        if not why:
            return sid, None
        rows = c.execute("select role,text from messages where conv=? and role!='notice' order by id desc limit 40", (sid,)).fetchall()
        opened = c.execute('select created from conversations where id=?', (sid,)).fetchone()['created']
        text = session_rotation.handoff_text([(r['role'], r['text']) for r in reversed(rows)], why, opened)
        new = self._new_conv(c)
        c.execute('insert into rotations(conv,parent,reason,handoff,created) values(?,?,?,?,?)',
                  (new, sid, why, text, time.time()))
        return new, why

    def reply(self, sid, submission):
        with self._db() as c:
            r = c.execute('select state,live from submissions where submission=? and conv=?', (submission, sid)).fetchone()
            # Rattrapage après coupure SSE : ne jamais relancer le tour ni
            # prendre la dernière réponse d'une autre demande du même fil.
            if r and r['live'] and r['state'] == 'done':
                answer = c.execute("select text from messages where conv=? and submission=? and role='assistant' "
                                   'order by id desc limit 1', (sid, submission)).fetchone()
                if answer:
                    return {'state': 'ready', 'detail': 'done', 'voice_reply': answer['text']}
        if r is None:
            return {'state': 'waiting'}
        return {'state': {'queued': 'working', 'running': 'working', 'steered': 'working', 'done': 'ready'}.get(r['state'], 'ready'),
                'detail': r['state']}

    # -- fil vivant : comptes rendus des travaux de fond -----------------------
    def cursor(self, key):
        with self._db() as c:
            r = c.execute('select v from feed_cursors where k=?', (key,)).fetchone()
        return r['v'] if r else None

    def recent_cron_failure(self, job, sig, since):
        with self._db() as c:
            for r in c.execute("select ref from messages where role='notice' and kind='cron' and ts>?", (since,)):
                try:
                    ref = json.loads(r['ref'] or '{}')
                except ValueError:
                    continue
                if ref.get('job') == job and ref.get('sig') == sig:
                    return True
        return False

    def commit_feed(self, notices, cursors):
        """Poste les comptes rendus (rattachés à leur source) et avance les curseurs : une seule transaction,
        donc jamais de doublon après un redémarrage. Renvoie le nombre de messages réellement ajoutés.
        Un jalon (`conv`, `seen`, `kind`) va dans le fil indiqué (jamais dans un autre) et n'est pas relu par l'agent."""
        posted = []
        with self._lock, self._db() as c:
            cid = c.execute('select id from conversations where active=1 order by created desc').fetchone()['id']
            for n in notices:
                conv = n.get('conv')
                if conv and not c.execute('select 1 from conversations where id=?', (conv,)).fetchone():
                    conv = None
                conv = conv or cid
                cur = c.execute('insert or ignore into messages(conv,role,text,ts,source,kind,ref,seen) '
                                'values(?,?,?,?,?,?,?,?)',
                                (conv, 'notice', n['text'], time.time(), n['source'], n.get('kind') or n['ref'].get('type', 'notice'),
                                 json.dumps(n['ref'], ensure_ascii=False), int(n.get('seen') or 0)))
                if cur.rowcount:
                    posted.append((conv, n))
            for k, v in cursors.items():
                c.execute('insert into feed_cursors(k,v) values(?,?) on conflict(k) do update set v=excluded.v', (k, v))
        for conv, n in posted:
            self._publish(conv, {"type": "feed", 'text': n['text'], 'ref': n['ref']})
            if not n['ref'].get('recette'):   # données fictives de recette : jamais copiées vers Telegram
                self._mirror('notice', n['text'], 'n:' + n['source'], n['ref'])
        return len(posted)

    def start_feed(self, feed, interval=5):
        report_local_summary.enabled = False  # pas de réécriture des archives privées
        def loop():
            while True:
                try:
                    feed.poll_once()
                except Exception:
                    pass
                try:
                    if self.tasks:
                        self.tasks.tick()
                except Exception:
                    pass

                time.sleep(interval)
        threading.Thread(target=loop, daemon=True, name='mc-feed').start()

    def start_relances(self, interval=5):
        """Fil propre aux relances : la lecture de la messagerie (lente) ne retarde jamais le fil vivant."""
        def loop():
            while True:
                try:
                    self.relances.tick()
                except Exception:
                    pass
                time.sleep(interval)
        threading.Thread(target=loop, daemon=True, name='mc-relances').start()

    def publish_active(self, event):
        """Événement pour les écrans ouverts sur la conversation active (ex. nouveaux comptes rendus)."""
        try:
            self._publish(self.active_id(), event)
        except Exception:
            pass

    def _report_items(self, light=False):
        """Entrées de Comptes rendus par clé stable (sans le contenu des cartes) : sert à la liste et aux pastilles.
        light=True : métadonnées et début du texte seulement (assez pour reconnaître un historique vide), sans le
        texte complet ni aucune lecture de carte ; l'appelant complète ensuite les seules entrées de sa page."""
        items = {}
        text_col = 'substr(text,1,%d) as text' % REPORT_TEXT_PREFIX if light else 'text'
        with self._db() as c:
            for r in c.execute("select id,ts,%s,source,kind,ref from messages where role='notice' and kind in ('kanban','delegation','cron')" % text_col):
                if not is_report_notice(r['kind'], r['ref']):
                    continue
                try:
                    ref = json.loads(r['ref'] or '{}')
                except ValueError:
                    ref = {}
                key = r['source'] or 'msg:%d' % r['id']
                text = self._notice_text(r['kind'], r['source'], ref, r['text'])
                if text is None:
                    continue
                if light:
                    text = text[:REPORT_TEXT_PREFIX]
                it = {'key': key, 'ts': r['ts'], 'type': 'cron_alert' if r['kind'] == 'cron' else r['kind'],
                      'state': ref.get('state') or 'done', 'text': text, 'ref': ref,
                      'source': {'kanban': 'Carte Kanban', 'delegation': 'Délégation', 'cron': 'Tâche planifiée'}[r['kind']],
                      'task': ref.get('task'), 'board': ref.get('board'), 'title': ref.get('title')}
                if light:
                    it['_msg_id'], it['_msg_kind'], it['_msg_source'] = r['id'], r['kind'], r['source']
                items[key] = it
            for r in c.execute("select key,ts,kind,job,name,state,channel,%s,ref from reports where kind!='ignored'" % text_col):
                it = items.get(r['key'])
                row = {'key': r['key'], 'ts': it['ts'] if it else r['ts'], 'type': r['kind'], 'state': r['state'],
                       'text': r['text'], 'ref': json.loads(r['ref'] or '{}'), 'source': r['name'] or r['job'],
                       'channel': r['channel'], 'job': r['job']}
                if light:
                    row['_report_key'] = r['key']
                items[r['key']] = row
        return items

    def _hydrate_reports(self, page):
        """Texte complet et compte rendu vivant des cartes UNIQUEMENT pour les entrées de la page (jamais tout
        l'historique) ; les autres entrées gardent leurs seules métadonnées."""
        if not page:
            return page
        msg_ids = [i['_msg_id'] for i in page if i.get('_msg_id') is not None and i.get('_report_key') is None]
        rep_keys = [i['_report_key'] for i in page if i.get('_report_key') is not None]
        texts = {}
        with self._db() as c:
            if msg_ids:
                for r in c.execute("select id,text from messages where id in (%s)" % ','.join('?' * len(msg_ids)), msg_ids):
                    texts[('m', r['id'])] = r['text']
            if rep_keys:
                for r in c.execute("select key,text from reports where key in (%s)" % ','.join('?' * len(rep_keys)), rep_keys):
                    texts[('r', r['key'])] = r['text']
        for it in page:
            rep_from = it.pop('_report_key', None)
            msg_id = it.pop('_msg_id', None)
            kind, source = it.pop('_msg_kind', None), it.pop('_msg_source', None)
            src = ('r', rep_from) if rep_from is not None else ('m', msg_id)
            if src in texts:
                full = texts[src] or ''
                if rep_from is None and kind is not None:
                    full = self._notice_text(kind, source, it.get('ref') or {}, full) or full
                it['text'] = full
            if it.get('type') == 'kanban' and it.get('state') == 'done' and it.get('task') and self.card_reader:
                try:
                    it['report'] = self.card_reader(it.get('board'), it['task'])
                except Exception:
                    it['report'] = None
            rep = it.get('report') if isinstance(it.get('report'), dict) else None
            if rep:
                it['a_retenir'] = rep.get('a_retenir') or report_summary.a_retenir(rep.get('content') or '', rep.get('conclusion') or '')
            else:
                it['a_retenir'] = report_summary.a_retenir(it.get('text') or '')
                report_local_summary.attach(it, it['key'], it.get('text') or '')
        return page

    def report_reply_context(self, key):
        """Contexte vérifié du compte rendu désigné par `key` : titre, date, « À retenir » et extrait borné.
        Le client n'envoie qu'une clé ; le contenu vient toujours du serveur et d'un compte rendu existant."""
        if not isinstance(key, str) or not (0 < len(key) <= 200) or re.search(r'[\x00-\x1f\x7f\s]', key):
            raise ValueError('Référence de compte rendu invalide')
        items = self._report_items(light=True)
        it = items.get(key)
        if it is None:
            raise ValueError('Compte rendu introuvable')
        page = [it]
        self._hydrate_reports(page)
        it = page[0]
        rep = it.get('report') if isinstance(it.get('report'), dict) else {}
        content = str(rep.get('content') or '') if rep else ''
        text = str(it.get('text') or '')
        if not (content.strip() or str(rep.get('conclusion') or '').strip() or text.strip()):
            raise ValueError('Compte rendu vide')
        title = (it.get('title') or rep.get('title') or it.get('source') or 'Compte rendu').strip()
        date = time.strftime('%d/%m/%Y %H:%M', time.localtime(it['ts']))
        ctx = report_summary.context_from_report(key, title, date, rep, text)
        return {'key': key, 'title': title, 'date': date, 'context': ctx}

    def report_index(self):
        """Pastilles : [(clé, ts, tâche, vide)] des comptes rendus, sans lire le contenu des cartes (appel fréquent)."""
        out = []
        for k, it in self._report_items(light=True).items():
            out.append({'key': k, 'ts': it['ts'], 'task': it.get('task') or (it.get('ref') or {}).get('task'), 'empty': it['text'].startswith(reports.EMPTY_PREFIX)})
        return out

    def reports_list(self, limit=REPORT_PAGE_SIZE, before=None, kind=None, empty=False, cursor=None, key=None):
        """Onglet « Comptes rendus » : notices du fil vivant (cartes terminées/échouées, délégations, alertes cron)
        + exécutions cron livrées (briefs, rapports). Une seule entrée par clé de source ; les messages humains et les
        réponses de GONA n'y figurent jamais (classement par rôle et provenance, pas par le texte).

        Limitation à la source : 10 entrées par page, deux pages au plus (20 entrées), jamais de troisième. Seule la
        page demandée est complétée (texte complet, compte rendu vivant des cartes) : le reste de l'historique n'est
        ni lu en entier ni relu. `next_cursor` ouvre la seconde page ; `before` (anciens appelants) aussi. `key`
        sert un lien direct (notification) : une seule entrée, même ancienne, sans élargir la pagination."""
        limit = max(1, min(int(limit or REPORT_PAGE_SIZE), REPORT_PAGE_SIZE))
        before = float(before) if before not in (None, '') else None
        cur = _report_cursor_decode(cursor) if cursor else None
        empty_counts = {t: 0 for t in REPORT_TYPES}
        if cursor and cur is None:
            return {'items': [], 'counts': empty_counts, 'total': 0, 'empty': 0, 'more': False,
                    'next_before': None, 'next_cursor': None, 'page': 2, 'page_size': limit, 'max_pages': REPORT_MAX_PAGES}
        page_no = cur['p'] if cur else (2 if before is not None else 1)
        items = self._report_items(light=True)
        if key not in (None, ''):
            it = items.get(key)
            if it is None:
                return {'items': [], 'counts': empty_counts, 'total': 0, 'empty': 0, 'more': False,
                        'next_before': None, 'next_cursor': None, 'page': 1, 'page_size': 1, 'max_pages': REPORT_MAX_PAGES}
            it['empty'] = it['text'].startswith(reports.EMPTY_PREFIX)
            self._hydrate_reports([it])
            return {'items': [it], 'counts': empty_counts, 'total': 1, 'empty': 0, 'more': False,
                    'next_before': None, 'next_cursor': None, 'page': 1, 'page_size': 1, 'max_pages': REPORT_MAX_PAGES}
        allitems = sorted(items.values(), key=lambda i: (-i['ts'], i['key']))   # ordre stable : date, puis clé
        for i in allitems:
            i['empty'] = i['text'].startswith(reports.EMPTY_PREFIX)   # historique sans contenu conservé : identifié, masqué par défaut
        n_empty = sum(1 for i in allitems if i['empty'])
        if not empty:
            allitems = [i for i in allitems if not i['empty']]
        counts = {t: 0 for t in REPORT_TYPES}
        for i in allitems:
            counts[i['type']] = counts.get(i['type'], 0) + 1
        total = len(allitems)
        if page_no < 1 or page_no > REPORT_MAX_PAGES:   # aucune troisième page, même avec un curseur bricolé
            return {'items': [], 'counts': counts, 'total': total, 'empty': n_empty, 'more': False,
                    'next_before': None, 'next_cursor': None, 'page': page_no, 'page_size': limit, 'max_pages': REPORT_MAX_PAGES}
        shown = [i for i in allitems if (kind in (None, '', 'all') or i['type'] == kind)]
        if cur:
            shown = [i for i in shown if i['ts'] < cur['t'] or (i['ts'] == cur['t'] and i['key'] > cur['k'])]
        elif before is not None:
            shown = [i for i in shown if i['ts'] < before]
        page = shown[:limit]
        next_cursor = _report_cursor_encode(page[-1]['ts'], page[-1]['key']) if page_no == 1 and len(shown) > limit and page else None
        self._hydrate_reports(page)
        return {'items': page, 'counts': counts, 'total': total, 'empty': n_empty,
                'more': bool(next_cursor), 'next_before': page[-1]['ts'] if next_cursor else None,
                'next_cursor': next_cursor, 'page': page_no, 'page_size': limit, 'max_pages': REPORT_MAX_PAGES}

    def _notice_text(self, kind, source, ref, text):
        if kind == 'kanban' and self.kanban_failure_reader and isinstance(ref, dict):
            return self.kanban_failure_reader(source, ref, text)
        return text

    def _notices_for_agent(self, c):
        """Comptes rendus de fond pas encore montrés à l'agent : en tête de son prochain tour."""
        # Les lignes d'objectif (/goal) sont des repères du fil : jamais du contexte pour l'agent.
        rows = c.execute("select id,text,kind,source,ref from messages where role='notice' and seen=0 and kind!='goal' order by id desc limit ?",
                         (MAX_NOTICES_TO_AGENT,)).fetchall()
        rows.reverse()
        reps = c.execute("select key,ts,name,text from reports where seen=0 and kind!='ignored' order by ts desc limit ?",
                         (MAX_REPORTS_TO_AGENT,)).fetchall()
        reps.reverse()
        if not rows and not reps:
            return '', []
        lines = []
        for r in rows:
            try:
                ref = json.loads(r['ref'] or '{}')
            except ValueError:
                ref = {}
            text = self._notice_text(r['kind'], r['source'], ref, r['text'])
            if text is not None:
                lines.append('- ' + ' · '.join(x.strip() for x in text.replace('**', '').splitlines() if x.strip()))
        head = ('[Comptes rendus de travaux de fond reçus depuis ton dernier échange (déjà affichés à l\'utilisateur ; '
                'ne les répète pas, tiens-en compte)]\n')
        out = head + '\n'.join(lines) + '\n' if lines else ''
        if reps:   # rapports et briefs de tâches planifiées : début seulement, le détail est dans l'onglet Comptes rendus
            out += ('[Rapports automatiques envoyés à l\'utilisateur (onglet Comptes rendus) ; s\'il y répond, '
                    'ce sont eux qu\'il commente]\n')
            for r in reps:
                body = ' '.join(r['text'].replace('**', '').split())
                out += '- %s (%s) : %s\n' % (r['name'], time.strftime('%d/%m %H:%M', time.localtime(r['ts'])),
                                             body[:700] + ('…' if len(body) > 700 else ''))
        return out + '\n[Message de l\'utilisateur]\n', [r['id'] for r in rows] + [r['key'] for r in reps]

    # -- envoi idempotent ----------------------------------------------------
    def send(self, sid, text, submission, origin='mc', live=False, reply_report=None):
        self._conv(sid)
        # Un tour peut attendre une autorisation (fichier protégé) : un nouveau message la refuse pour libérer le fil
        # tout de suite (jamais d'approbation automatique), puis suit son cours normalement.
        if self.prompts(sid):
            with self._db() as c:
                dup = c.execute('select 1 from submissions where submission=?', (submission,)).fetchone()
            if not dup:
                self._deny_pending(sid, 'Nouveau message reçu : l’action qui attendait ton accord a été refusée pour libérer le fil.')
        rr_meta = None
        if reply_report is not None:
            key = reply_report.get('key') if isinstance(reply_report, dict) else reply_report
            rr_meta = self.report_reply_context(key)   # ValueError si la référence n'existe pas
        rr_store = json.dumps({'key': rr_meta['key'], 'title': rr_meta['title'], 'date': rr_meta['date']}, ensure_ascii=False) if rr_meta else None
        with self._lock, self._db() as c:
            if c.execute('select 1 from submissions where submission=?', (submission,)).fetchone():
                return {'ok': True, 'session': sid, 'state': 'duplicate'}
            sid, rotated = self._maybe_rotate(c, sid)
            now = time.time()
            # Agent déjà au travail : le message rejoint le tour en cours (steer), comme dans Telegram.
            # Refus du moteur (tour en fin, pas encore lancé) : file d'attente, traité juste après.
            current = self._live.get(sid) or {}
            run_id = current.get('run_id') if current.get('running') else None
            # A text message must not inherit the voice memory policy of an in-flight turn.
            if run_id and self._targeted_live_memory():
                active = c.execute('select live from submissions where submission=?', (current.get('sub'),)).fetchone()
                if active is not None and bool(active['live']) != bool(live):
                    run_id = None
            steered = False
            if run_id:
                steer_text = rr_meta['context'] + '\n' + "[Message de l'utilisateur]\n" + text if rr_meta else text
                try:
                    steered = bool(self.client.steer(run_id, steer_text).get('accepted'))
                except HermesError:
                    steered = False
            c.execute('insert into submissions(submission,conv,text,created,state,run_id,origin,live,reply_report) values(?,?,?,?,?,?,?,?,?)',
                      (submission, sid, text, now, 'steered' if steered else 'queued', run_id if steered else None, origin, int(bool(live)), rr_store))
            c.execute('insert into messages(conv,role,text,ts,submission) values(?,?,?,?,?)', (sid, 'user', text, now, submission))
            # Le worker lit sur une autre connexion dès _enqueue. Sous charge,
            # il pouvait lire avant le commit et perdre le tour avant writing.
            c.commit()
            if origin != 'mc':   # message venu d'une autre interface (Telegram) : les écrans ouverts relisent le fil
                self._publish(sid, {'type': 'refresh'})
            if steered:
                self._live[sid].setdefault('steered', []).append(submission)
            else:
                self._enqueue(sid, ('run', submission, None))
        if steered:
            self._publish(sid, {'type': 'steered', 'submission': submission})
        if origin == 'mc':
            self._mirror('user', text, 'u:' + submission)
        return {'ok': True, 'session': sid, 'state': 'steered' if steered else 'queued', 'rotated': rotated}

    def note_live_exchange(self, sid, user, assistant, key):
        """Live rapide : échange traité directement par la voix Realtime (salutation, politesse). Écrit dans le fil (idempotent
        par clé) et sera rappelé à Hermes au prochain tour, pour que la session reste la mémoire unique."""
        self._conv(sid)
        user, assistant = ' '.join(user.split())[:1200], ' '.join(assistant.split())[:1200]
        if not user or not assistant:
            return {'ok': True, 'stored': False}
        now = time.time()
        with self._lock, self._db() as c:
            if c.execute('select 1 from messages where source=?', ('rt:' + key + ':u',)).fetchone():
                return {'ok': True, 'stored': False}
            c.execute('insert into messages(conv,role,text,ts,source) values(?,?,?,?,?)', (sid, 'user', user, now, 'rt:' + key + ':u'))
            c.execute('insert into messages(conv,role,text,ts,source) values(?,?,?,?,?)', (sid, 'assistant', assistant, now + 0.001, 'rt:' + key + ':a'))
            self._rt_pending.setdefault(sid, []).append((user, assistant))
            del self._rt_pending[sid][:-8]
        self._publish(sid, {'type': 'refresh'})
        return {'ok': True, 'stored': True}

    def _mirror(self, kind, text, key, ref=None):
        """Copie vers l'interface secondaire (Telegram). Un échec ici ne touche jamais le fil."""
        if self.mirror is None:
            return
        try:
            self.mirror(kind, text, key, ref)
        except Exception:
            pass

    def _enqueue(self, sid, item):
        with self._lock:
            q = self._workers.get(sid)
            if q is None:
                q = self._workers[sid] = queue.Queue()
                threading.Thread(target=self._worker, args=(sid, q), daemon=True).start()
            q.put(item)

    def _set_state(self, submission, state):
        with self._db() as c:
            c.execute('update submissions set state=? where submission=?', (state, submission))

    def _publish(self, sid, event):
        with self._lock:
            for q in list(self._subs.get(sid, [])):
                q.put(event)

    def _worker(self, sid, q):
        while True:
            kind, submission, run_id = q.get()
            try:
                if kind == 'resume':
                    self._live[sid] = {'running': True, 'text': '', 'run_id': run_id, 'sub': submission}
                    self._publish(sid, {'type': 'writing', 'submission': submission})
                    self._watch(sid, submission, run_id)
                else:
                    self._run_turn(sid, submission)
                # Objectif natif : le juge Hermes repasse après un tour réussi, sauf si un message de
                # Thibaud attend déjà (il passe d'abord ; son propre tour sera jugé à son tour).
                if q.empty():
                    try:
                        self._goal_after_turn(sid, q)
                    except Exception:
                        pass
            except Exception:
                self._lost_demand(sid, submission, (), 'erreur pendant le tour')

    def _finish(self, sid, submission, text, state, steered=(), answers=None):
        now = time.time()
        epoch = (self._live.get(sid) or {}).get('goal_epoch', self._goal_epoch.get(sid, 0))
        pairs = list(answers) if answers is not None else ([(submission, text)] if text else [])
        with self._lock, self._db() as c:
            c.execute('update submissions set state=? where submission=?', (state, submission))
            for s in steered:   # messages ajoutés pendant le tour : répondus par ce tour
                c.execute("update submissions set state=? where submission=? and state='steered'", (state, s))
            for sub_i, txt_i in pairs:   # une réponse par message, chacune rattachée à son message
                if txt_i:
                    c.execute('insert into messages(conv,role,text,ts,submission) values(?,?,?,?,?)',
                              (sid, 'assistant', txt_i, now, sub_i))
            self._live[sid] = {'running': False, 'text': '', 'run_id': None}
        if state in ('done', 'cancelled', 'failed'):
            # Seul un tour réussi et non interrompu alimente le juge d'objectif (même règle que le flux Telegram).
            self._goal_last[sid] = {'status': state, 'output': (text or '') if state == 'done' else '', 'epoch': epoch}
        self._prompt_clear(sid)   # tour fini ou interrompu : plus aucune autorisation en attente pour cette conversation
        self._publish(sid, {'type': 'complete', 'submission': submission, 'text': text, 'status': 'error' if state == 'failed' else (
            'interrupted' if state == 'cancelled' else 'complete')})
        if text:
            self._mirror('assistant', text, 'a:' + submission)

    def _targeted_live_memory(self):
        return self.profile in ('gpt5', 'live-bench') and (Path(self.db_path).parent / 'live-targeted-memory.enabled').is_file()

    def _run_turn(self, sid, submission):
        with self._db() as c:
            row = c.execute('select text,live,reply_report from submissions where submission=?', (submission,)).fetchone()
            text, vocal = row['text'], bool(row['live'])
            session = c.execute('select hermes_session from conversations where id=?', (sid,)).fetchone()['hermes_session']
            link = c.execute('select handoff from rotations where conv=? and sent=0', (sid,)).fetchone()
            prefix, notice_ids = self._notices_for_agent(c)
            c.execute("update submissions set state='running' where submission=?", (submission,))
        direct = self._rt_pending.pop(sid, [])
        if direct:   # échanges de la voix Realtime déjà dits à voix haute : la session Hermes les connaît
            prefix = ('[Échanges vocaux directs (Live rapide), déjà dits à voix haute]\n'
                      + ''.join('- Thibaud : %s\n- GONA : %s\n' % d for d in direct)
                      + (prefix or '[Message de l\'utilisateur]\n'))
        instructions = link['handoff'] if link else None
        if vocal:
            voice_guide = live_voice.INSTRUCTIONS
            if self._targeted_live_memory():
                voice_guide += '\n\n' + live_voice.TARGETED_MEMORY
            instructions = (instructions + '\n\n' + voice_guide) if instructions else voice_guide
        if self.tasks:
            try:
                ctx = self.tasks.agent_context()
            except Exception:
                ctx = ''
            if ctx and not prefix:
                prefix = '[Message de l\'utilisateur]\n'
            if ctx:
                prefix = ctx + prefix
            guide = self.tasks.instructions(self.script)
            instructions = (instructions + '\n\n' + guide) if instructions else guide
        if self.compta_script:
            guide = COMPTA_VOCAL_INSTRUCTIONS.format(script=self.compta_script)
            instructions = (instructions + '\n\n' + guide) if instructions else guide
        if row['reply_report']:   # contexte serveur du compte rendu visé (clé vérifiée ; rien n'est pris du client)
            try:
                ctx = self.report_reply_context((json.loads(row['reply_report']) or {}).get('key'))['context']
            except Exception:
                ctx = ''
            if ctx:
                prefix = ctx + '\n' + (prefix or "[Message de l'utilisateur]\n")
        self._live[sid] = {'running': True, 'text': '', 'run_id': None, 'sub': submission,
                           'goal_epoch': self._goal_epoch.get(sid, 0)}
        self._publish(sid, {'type': 'writing', 'submission': submission})
        try:
            cfg = self.settings()
            run_id = self.client.start_run(prefix + text, session, submission, instructions=instructions,
                                           model=(cfg.get('model') or (live_voice.MODEL if vocal else None) or None), provider=cfg.get('provider'),
                                           reasoning=(cfg.get('reasoning') or live_voice.REASONING) if vocal else cfg.get('reasoning'))
        except HermesError as exc:
            return self._lost_demand(sid, submission, (), 'moteur indisponible',
                                     prefix='Le moteur est indisponible (%s). ' % exc)
        with self._db() as c:
            c.execute('update submissions set run_id=? where submission=?', (run_id, submission))
            for nid in notice_ids:
                if isinstance(nid, str):
                    c.execute('update reports set seen=1 where key=?', (nid,))
                else:
                    c.execute('update messages set seen=1 where id=?', (nid,))
            if link:
                c.execute('update rotations set sent=1 where conv=?', (sid,))
        self._live[sid]['run_id'] = run_id
        self._watch(sid, submission, run_id)

    MAX_TURN_S = 4 * 3600

    @staticmethod
    def _split_answers(submission, steered, done, final):
        """Réponses d'un tour où des messages ont rejoint le tour en cours (steer).

        Hermes ne rend que la dernière réponse dans `output` ; les réponses déjà dites avant un outil ne sont que
        dans le flux. Cas réel 23/12/2026 : la réponse au 1er message (266 car.) était perdue, la finale (220 car.)
        écrasait tout. Chaque réponse retrouve le message qu'elle a répondu."""
        if not steered or not done:
            return None
        subs = [submission] + list(steered)
        parts = [t for t in done if t] + ([final] if final else [])
        return [(subs[min(i, len(subs) - 1)], parts[i]) for i in range(max(len(subs), len(parts))) if i < len(parts)]

    def _watch(self, sid, submission, run_id):
        """Suit un tour jusqu'à son état final. Le flux SSE sert l'affichage en direct ; s'il tombe
        (outil silencieux > 10 min, redémarrage réseau), on continue par l'état du tour, sans limite courte."""
        acc, allacc, done = [], [], []   # acc = texte depuis le dernier outil ; done = réponses finies avant un outil
        try:
            for ev in self.client.events(run_id):
                kind = ev.get('event', '')
                if kind == 'message.delta':
                    d = ev.get('delta') or ev.get('text') or ''
                    if d:
                        acc.append(d); allacc.append(d)
                        self._live[sid]['text'] = ''.join(acc)
                        self._publish(sid, {'type': 'delta', 'submission': submission, 'text': d})
                elif kind == 'tool.started':
                    seg = ''.join(acc).strip()
                    if seg:
                        done.append(seg)   # réponse complète dite avant l'outil (à garder si un message a rejoint le tour)
                    acc = []   # le texte écrit avant un outil est intermédiaire : il ne doit pas revenir au rattrapage
                    self._live[sid]['text'] = ''
                    self._publish(sid, {'type': 'tool', 'name': str(ev.get('tool', '')), 'preview': str(ev.get('preview', ''))[:200]})
                elif kind == 'tool.completed':
                    self._publish(sid, {'type': 'tool_done', 'name': str(ev.get('tool', '')), 'is_error': bool(ev.get('error'))})
                elif kind == 'approval.request':
                    self._prompt_open(sid, run_id, ev)
                elif kind == 'approval.responded':
                    self._prompt_settle(sid, str(ev.get('request_id') or ''))
        except HermesError:
            pass
        # L'état final vient toujours du moteur, pas du flux relayé.
        st, end, last_ok = {}, time.time() + self.MAX_TURN_S, time.time()
        while time.time() < end:
            try:
                st = self.client.status(run_id); last_ok = time.time()
            except HermesError:
                if time.time() - last_ok > lost_turn_delay_s():   # moteur muet depuis le délai du filet : tour mort
                    st = {}
                    break
                time.sleep(2); continue
            if st.get('status') in ('completed', 'failed', 'cancelled'):
                break
            time.sleep(self.POLL_S)
        if self._turn_closed(submission):
            return   # le filet « tour mort » a déjà conclu ce message (jamais deux réponses ni deux cartes)
        status, output = st.get('status', 'unknown'), str(st.get('output') or '').strip()
        steered = list((self._live.get(sid) or {}).get('steered') or [])
        if st.get('pending_steer') and steered:
            # message arrivé trop tard pour ce tour : traité au tour suivant, jamais perdu
            for s in steered:
                self._set_state(s, 'queued'); self._enqueue(sid, ('run', s, None))
            steered = []
        if status == 'completed':
            final = output or ''.join(acc).strip() or ''.join(allacc).strip()
            if not final or is_lost_demand_notice(final):
                self._lost_demand(sid, submission, steered, 'réponse vide ou avis d’échec du moteur')
            else:
                self._finish(sid, submission, final, 'done', steered,
                             answers=self._split_answers(submission, steered, [s for s in done if s != final], final))
        elif status == 'cancelled':
            txt = output or ''.join(acc).strip() or ''.join(allacc).strip()
            if is_lost_demand_notice(txt):
                self._lost_demand(sid, submission, steered, 'tour arrêté avant réponse')
            else:
                if not txt or is_interrupt_notice(txt):
                    txt = 'Tour interrompu.'   # jamais le message anglais « interrupted before processing started »
                self._finish(sid, submission, txt, 'cancelled', steered)
        elif output:
            # Tour arrêté par une limite (budget d'itérations, etc.) mais avec un bilan : on le montre.
            if is_lost_demand_notice(output):
                self._lost_demand(sid, submission, steered, 'avis d’échec du moteur')
            else:
                self._finish(sid, submission, output, 'done', steered)
        else:
            why = {'unknown': 'le moteur ne répond plus'}.get(status, str(st.get('turn_exit_reason') or st.get('error') or 'échec du moteur'))[:160]
            self._lost_demand(sid, submission, steered, why)

    def _turn_closed(self, submission):
        with self._db() as c:
            r = c.execute('select state from submissions where submission=?', (submission,)).fetchone()
        return bool(r) and r['state'] not in ('queued', 'running', 'steered')

    # -- demandes perdues : un tour en échec n'efface jamais un message de Thibaud ----------------------
    def _lost_demand(self, sid, submission, steered=(), why='', prefix=''):
        """Tour fini sans réponse : le fil dit clairement, en français, que la demande n'a pas été traitée ;
        une alerte est postée et une carte de suivi est créée dans le board gona avec le message d'origine.

        Une seule trace par message (source `perdue:<submission>` + clé d'idempotence Kanban) : un rejeu, le
        filet des tours morts ou un second appel ne créent jamais deux cartes. Le tour n'est jamais relancé."""
        now = time.time()
        if self._turn_closed(submission):
            return   # ce message a déjà sa conclusion (réponse, ou alerte + carte) : jamais de doublon
        subs = [submission] + [s for s in (steered or ()) if s and s != submission]
        replies = {s: self._lost_one(sid, s, why, now, prefix) for s in subs}
        self._finish(sid, submission, replies[submission], 'failed', steered,
                     answers=[(s, replies[s]) for s in subs])

    def _lost_one(self, sid, sub, why, now, prefix=''):
        """Alerte + carte pour UN message perdu ; renvoie la phrase française à afficher dans le fil."""
        with self._db() as c:
            row = c.execute('select text, conv, created from submissions where submission=?', (sub,)).fetchone()
        conv = row['conv'] if row else sid
        text = row['text'] if row else ''
        created = row['created'] if row else now
        with self._lock, self._db() as c:
            card_id, notice_txt, added = write_lost_demand_trace(c, sub, text, conv, created, why, now, self.lost_card)
        if added:
            self._publish(conv, {'type': 'feed', 'text': notice_txt, 'ref': lost_demand_ref(card_id)})
        return prefix + (LOST_DEMAND_TEXT if card_id else LOST_DEMAND_NO_CARD)

    def check_dead_turns(self, now=None):
        """Filet « tour mort » : un message de Thibaud sans réponse et sans tour vivant est signalé comme perdu.

        Un tour encore suivi dans ce processus (ou un message en file derrière un tour vivant) n'est jamais touché :
        aucun faux positif sur les tours longs. Dédupliqué par message (source `perdue:<submission>`)."""
        now = time.time() if now is None else float(now)
        delay = lost_turn_delay_s()
        with self._db() as c:
            rows = c.execute(
                "select s.submission, s.conv, s.state from submissions s "
                "where s.state in ('queued','running','steered') and s.created < ? "
                "and not exists (select 1 from messages m where m.submission=s.submission and m.role='assistant') "
                "and not exists (select 1 from messages p where p.source='perdue:' || s.submission) "
                "order by s.created", (now - delay,)).fetchall()
        done = []
        for r in rows:
            live = self._live.get(r['conv']) or {}
            if live.get('running'):
                if live.get('sub') == r['submission']:
                    continue   # tour suivi dans ce processus : c'est son veilleur qui conclut
                if r['state'] == 'queued':
                    continue   # en file derrière un tour vivant : traité juste après
            self._lost_demand(r['conv'], r['submission'], (), 'aucune réponse après %d min' % max(1, int(delay // 60)))
            done.append(r['submission'])
        return done

    def start_watchdog(self, interval=30):
        """Lance le filet des tours morts (premier passage après un délai : un tour repris au démarrage a le temps)."""
        def loop():
            while True:
                time.sleep(interval)
                try:
                    self.check_dead_turns()
                except Exception:
                    pass
        threading.Thread(target=loop, daemon=True, name='mc-watchdog').start()

    POLL_S = 2

    # -- autorisations (fichiers protégés, commandes dangereuses) -------------
    def prompts(self, sid):
        """Autorisations en attente d'une réponse dans cette conversation (pour le snapshot du flux)."""
        with self._lock:
            return [dict(e['prompt']) for e in (self._prompts.get(sid) or {}).values()]

    def _prompt_open(self, sid, run_id, ev):
        """Une autorisation est demandée : prompt publié (carton + annonce à voix haute) et minuteur de refus."""
        p = prompt_from_event(ev)
        if not p:
            return
        with self._lock:
            self._prompts.setdefault(sid, {})[p['prompt_id']] = {'prompt': p, 'run_id': run_id, 'ts': time.time()}
            old = self._prompt_timers.pop((sid, p['prompt_id']), None)
            if old:
                old.cancel()
            t = threading.Timer(approval_wait_s(), self._prompt_timeout, args=(sid, p['prompt_id']))
            t.daemon = True
            self._prompt_timers[(sid, p['prompt_id'])] = t
        t.start()
        self._publish(sid, {'type': 'control', 'prompt': p})

    def _prompt_timeout(self, sid, prompt_id):
        """Personne n'a répondu : l'action est REFUSÉE (silence n'est pas consentement) et le tour continue."""
        self._prompt_refuse(sid, prompt_id, 'Autorisation sans réponse : l’action a été refusée, GONA continue sans elle.')

    def _prompt_clear(self, sid, text=None):
        """Le tour est fini : les demandes en attente ne valent plus rien, sans réponse au moteur."""
        with self._lock:
            ids = list((self._prompts.get(sid) or {}).keys())
        for pid in ids:
            self._prompt_settle(sid, pid, text=text)

    def _prompt_settle(self, sid, prompt_id, text=None, auto=False):
        """Retire une demande de la liste, annule son minuteur et prévient les écrans (carton résolu).

        Le texte et le drapeau `auto` peuvent venir d'une note posée avant l'appel au moteur : l'événement
        `approval.responded` peut arriver avant que notre propre appel réseau ne revienne."""
        with self._lock:
            entry = (self._prompts.get(sid) or {}).pop(prompt_id, None)
            timer = self._prompt_timers.pop((sid, prompt_id), None)
            note = self._prompt_notes.pop((sid, prompt_id), None) or {}
        if timer:
            timer.cancel()
        text = text or note.get('text')
        auto = auto or bool(note.get('auto'))
        if entry:
            ev = {'type': 'control_settled', 'kind': entry['prompt']['kind'], 'prompt_id': prompt_id}
            if auto:
                ev['auto'] = True
            if text:
                ev['text'] = text[:300]
            self._publish(sid, ev)
        return entry

    def _prompt_refuse(self, sid, prompt_id, text=None):
        """Refuse une autorisation en attente (réponse choisie ou délai dépassé) ; jamais d'approbation automatique."""
        with self._lock:
            entry = (self._prompts.get(sid) or {}).get(prompt_id)
            if entry and text:
                self._prompt_notes[(sid, prompt_id)] = {'text': text, 'auto': True}
        if not entry:
            return False
        try:
            self.client.approval(entry['run_id'], prompt_id, 'deny')
        except HermesError:
            self._prompt_settle(sid, prompt_id)   # demande déjà levée côté moteur
            return False
        self._prompt_settle(sid, prompt_id, text=text, auto=True)
        if text:
            self._publish(sid, {'type': 'notice', 'text': text})
        return True

    def _deny_pending(self, sid, text):
        """Refuse toutes les autorisations en attente de la conversation (appelé hors verrou : réseau)."""
        with self._lock:
            ids = list((self._prompts.get(sid) or {}).keys())
        done = False
        for pid in ids:
            done = self._prompt_refuse(sid, pid, text) or done
        return done

    def respond_control(self, sid, prompt_id, choice):
        """Réponse de Thibaud à une autorisation (once, deny, session, always) transmise au tour Hermes en cours."""
        self._conv(sid)
        if choice not in APPROVAL_CHOICES:
            raise ValueError('Réponse invalide')
        text = 'Autorisation transmise : %s.' % choice_label(choice)
        with self._lock:
            entry = (self._prompts.get(sid) or {}).get(prompt_id)
            if not entry:
                raise ValueError('Demande d’autorisation expirée ou déjà traitée')
            self._prompt_notes[(sid, prompt_id)] = {'text': text, 'auto': False}   # pour l'événement approval.responded, qui peut précéder
        try:
            self.client.approval(entry['run_id'], prompt_id, choice)
        except HermesError as exc:
            with self._lock:
                self._prompt_notes.pop((sid, prompt_id), None)
            raise ValueError('Autorisation non transmise (%s)' % exc)
        self._prompt_settle(sid, prompt_id, text=text)
        self._publish(sid, {'type': 'notice', 'text': text})
        return {'ok': True, 'prompt_id': prompt_id, 'choice': choice}

    def interrupt(self, sid):
        """Barge-in du mode Live : arrête le tour en cours (la parole de l'utilisateur prime)."""
        self._conv(sid)
        live = self._live.get(sid) or {}
        run_id = live.get('run_id') if live.get('running') else None
        if not run_id:
            return {'ok': True, 'stopped': False}
        try:
            self.client.stop(run_id)
        except HermesError:
            return {'ok': True, 'stopped': False}
        self._prompt_clear(sid, text='Tour interrompu : la demande d’autorisation est abandonnée.')
        return {'ok': True, 'stopped': True}

    # -- flux SSE -----------------------------------------------------------
    def subscribe(self, sid):
        q = queue.Queue()
        with self._lock:
            self._subs.setdefault(sid, []).append(q)
            live = dict(self._live.get(sid) or {'running': False, 'text': ''})
            live['prompts'] = [dict(e['prompt']) for e in (self._prompts.get(sid) or {}).values()]
        return q, live

    def unsubscribe(self, sid, q):
        with self._lock:
            if q in self._subs.get(sid, []):
                self._subs[sid].remove(q)

    # -- tâches de fond lancées depuis le chat -----------------------------------
    def origin_of_turn(self, sid):
        """Message d'origine d'une tâche : le message que l'agent traite en ce moment, sinon le dernier message de l'utilisateur."""
        live = self._live.get(sid) or {}
        if live.get('running') and live.get('sub'):
            return live['sub']
        with self._db() as c:
            r = c.execute("select submission from messages where conv=? and role='user' and submission is not null order by id desc limit 1",
                          (sid,)).fetchone()
        return r['submission'] if r else None

    def start_task(self, title, done_when, brief, model=None):
        if not self.tasks:
            raise ValueError('Tâches de fond indisponibles')
        sid = self.active_id()
        return self.tasks.start(title, done_when, brief, sid, self.origin_of_turn(sid), model)

    def reply_to_task(self, sid, text, submission, task, origin='mc', decision_id=None):
        """Réponse ciblée (reply) : le message va à la carte (commentaire + reprise), pas à l'agent du chat."""
        self._conv(sid)
        if not self.tasks:
            raise ValueError('Tâches de fond indisponibles')
        with self._lock, self._db() as c:
            if c.execute('select 1 from submissions where submission=?', (submission,)).fetchone():
                return {'ok': True, 'session': sid, 'state': 'duplicate'}
        result = self.tasks.reply(task, text) if decision_id is None else self.tasks.reply(task, text, decision_id)   # d'abord l'effet : en cas d'échec, rien n'est enregistré
        now = time.time()
        with self._lock, self._db() as c:
            c.execute('insert into submissions(submission,conv,text,created,state,origin) values(?,?,?,?,?,?)', (submission, sid, text, now, 'done', origin))
            c.execute('insert into messages(conv,role,text,ts,submission,ref) values(?,?,?,?,?,?)',
                      (sid, 'user', text, now, submission, json.dumps({'type': 'reply', 'task': task}, ensure_ascii=False)))
        self._publish(sid, {'type': 'feed', 'text': result['note'], 'ref': {'type': 'reply', 'task': task}})
        self._mirror('notice', result['note'], 'r:' + submission, {'type': 'reply', 'task': task})
        return {'ok': True, 'session': sid, 'state': 'routed', 'task': task, 'note': result['note'], 'resumed': result['resumed']}

    # -- objectif persistant : /goal natif Hermes (état dans Hermes, juge Hermes) ----
    def _goal_parse(self, text):
        """Texte après « /goal ». Refuse les sous-commandes hors périmètre ; le reste est jugé par Hermes."""
        arg = re.sub(r'^/goal\b', '', text.strip(), count=1, flags=re.I).strip()
        first = arg.split(' ', 1)[0].lower() if arg else ''
        if first in GOAL_REFUSED:
            raise ValueError('Sous-commande /goal %s non disponible ici (réservée à Telegram) ; '
                             'utilise /goal, /goal pause, /goal resume ou /goal clear.' % first)
        return arg

    def _goal_command(self, sid, text):
        if not self.goal:
            return {'ok': False, 'error': 'Objectif indisponible sur cette instance.'}
        conv = self._conv(sid)
        try:
            arg = self._goal_parse(text)
        except ValueError as exc:
            return {'ok': False, 'error': str(exc)}
        with self._db() as c:
            last = c.execute("select text from messages where conv=? and role='user' order by id desc limit 1", (sid,)).fetchone()
        res = self.goal.command(conv['hermes_session'], arg, last['text'] if last else '')
        if not res.get('ok') and 'not_found' in str(res.get('error') or ''):
            return self._goal_fresh(sid, arg)
        if not res.get('ok'):
            return {'ok': False, 'error': goal_error(res.get('error'))}
        state = res.get('state')
        self._goal_state[sid] = state
        out = res.get('output') or ''
        if res.get('error'):
            return {'ok': False, 'error': out or 'Objectif : commande refusée par Hermes.'}
        self._goal_epoch[sid] = self._goal_epoch.get(sid, 0) + 1   # toute commande /goal annule une relance déjà jugée
        reply = {'ok': True, 'kind': 'goal', 'goal': state, 'text': out}
        prompt = res.get('prompt')
        if prompt:   # définir un objectif ou reprendre : Hermes fournit le prompt de départ
            self._goal_turn(sid, prompt, state, kickoff=bool(res.get('kickoff')))
            reply['started'] = True
        return reply

    def _goal_fresh(self, sid, arg):
        """Conversation sans session Hermes (aucun tour joué) : Hermes ne connaît pas encore l'objectif.
        État, pause, effacement : réponse honnête. Texte libre : il devient le premier tour ; Hermes pose
        l'objectif juste après ce tour (même état, même juge, aucune boucle parallèle)."""
        word = (arg.split(' ', 2))[0].lower() if arg else ''
        if arg == '--':
            word, arg = '--', ''
        if not arg or word in ('status', 'show'):
            return {'ok': True, 'kind': 'goal', 'goal': None, 'text': 'Aucun objectif actif.'}
        if word in ('pause', 'clear', 'stop', 'done'):
            return {'ok': True, 'kind': 'goal', 'goal': None, 'text': 'Aucun objectif actif.'}
        if word in ('resume', 'continue', 'unpause'):
            return {'ok': False, 'error': 'Aucun objectif à reprendre.'}
        text = arg.strip()
        if text.startswith('--'):
            text = text[2:].strip()
        if not text:
            return {'ok': False, 'error': 'Indique l’objectif : /goal <texte>.'}
        self._goal_epoch[sid] = self._goal_epoch.get(sid, 0) + 1
        self._goal_boot[sid] = {'text': text, 'epoch': self._goal_epoch[sid]}
        state = {'goal': text, 'status': 'active', 'turns_used': 0, 'max_turns': 0}
        self._goal_state[sid] = state
        self._goal_turn(sid, text, state, kickoff=True)
        return {'ok': True, 'kind': 'goal', 'goal': state, 'text': 'Objectif : ' + text[:200], 'started': True}

    def _goal_notice(self, sid, text, state=None):
        """Ligne d'objectif dans le fil (état, fin, pause), commune au direct et au rechargement."""
        ref = {'type': 'goal', 'state': (state or {}).get('status') or ''}
        with self._lock, self._db() as c:
            c.execute('insert into messages(conv,role,text,ts,kind,ref,seen) values(?,?,?,?,?,?,0)',
                      (sid, 'notice', text, time.time(), 'goal', json.dumps(ref, ensure_ascii=False)))
        self._publish(sid, {'type': 'feed', 'text': text, 'ref': ref})

    def _goal_turn(self, sid, prompt, state, kickoff=False):
        """Tour d'objectif (départ ou relance) : soumission normale, visible dans le fil, arrêtable par Stop."""
        state = state or {}
        goal = ' '.join(str(state.get('goal') or '').split())[:400]
        max_turns = int(state.get('max_turns') or 0)
        meta = '%d / %d tours' % (int(state.get('turns_used') or 0), max_turns) if max_turns else ''
        if kickoff:
            notice = '🎯 Objectif : %s' % goal + (' · %s maximum' % meta if meta else '')
        else:
            notice = '↻ Objectif en cours' + (' (%s)' % meta if meta else '') + ' : %s' % goal
        submission = 'goal-' + secrets.token_hex(8)
        ref = {'type': 'goal', 'state': state.get('status') or ''}
        with self._lock, self._db() as c:
            c.execute('insert into submissions(submission,conv,text,created,state,origin) values(?,?,?,?,?,?)',
                      (submission, sid, prompt, time.time(), 'queued', 'goal'))
            c.execute('insert into messages(conv,role,text,ts,kind,ref,seen) values(?,?,?,?,?,?,0)',
                      (sid, 'notice', notice, time.time(), 'goal', json.dumps(ref, ensure_ascii=False)))
            self._enqueue(sid, ('run', submission, None))
        self._publish(sid, {'type': 'feed', 'text': notice, 'ref': ref})

    def _goal_after_turn(self, sid, q):
        """Juge natif après un tour réussi : relance un tour si l'objectif reste actif, sinon affiche l'état."""
        if not self.goal:
            return
        info = self._goal_last.pop(sid, None)
        if not info or info.get('status') != 'done' or not (info.get('output') or '').strip():
            if self._goal_boot.pop(sid, None) is not None:   # premier tour interrompu ou en échec : pas d'objectif
                self._goal_state.pop(sid, None)
            return
        if self._goal_epoch.get(sid, 0) != info.get('epoch'):
            return
        try:
            conv = self._conv(sid)
        except ValueError:
            return
        boot = self._goal_boot.pop(sid, None)
        if boot is not None:
            if boot.get('epoch') != info.get('epoch'):
                self._goal_state.pop(sid, None)
                return   # Stop ou commande /goal pendant le premier tour : aucun objectif posé
            res = self.goal.command(conv['hermes_session'], boot['text'], '')
            if not res.get('ok'):
                self._goal_state.pop(sid, None)
                self._goal_notice(sid, '⚠ Objectif : Hermes n’a pas enregistré l’objectif — ' + goal_error(res.get('error')), None)
                return
            self._goal_state[sid] = res.get('state')
        if sid not in self._goal_state:   # premier tour de la conversation : lit l'état Hermes (une seule fois)
            probe = self.goal.state(conv['hermes_session'])
            if not probe.get('ok'):
                return
            self._goal_state[sid] = probe.get('state')
        if (self._goal_state.get(sid) or {}).get('status') != 'active':
            return   # pas d'objectif actif : aucun appel au juge
        self._publish(sid, {'type': 'notice', 'text': 'Objectif : Hermes vérifie si c’est terminé…'})
        res = self.goal.evaluate(conv['hermes_session'], info['output'])
        if self._goal_epoch.get(sid, 0) != info.get('epoch'):
            return   # Stop ou nouvelle commande /goal pendant la vérification : rien n'est relancé
        if not res.get('ok'):
            self._goal_notice(sid, '⚠ Objectif : vérification impossible — ' + goal_error(res.get('error')), self._goal_state.get(sid))
            return
        state = res.get('state')
        self._goal_state[sid] = state
        dec = res.get('decision') or {}
        verdict, reason = dec.get('verdict') or '', ' '.join(str(dec.get('reason') or '').split())[:240]
        goal = ' '.join(str((state or {}).get('goal') or '').split())[:400]
        meta = '%d / %d tours' % (int((state or {}).get('turns_used') or 0), int((state or {}).get('max_turns') or 0))
        if dec.get('should_continue') and dec.get('continuation_prompt'):
            if not q.empty():
                return   # un message de Thibaud attend : il passe d'abord, son tour sera jugé ensuite
            self._goal_turn(sid, dec['continuation_prompt'], state, kickoff=False)
        elif verdict == 'done':
            self._goal_notice(sid, '✓ Objectif atteint (%s) : %s%s' % (meta, goal, ' — ' + reason if reason else ''), state)
        elif verdict in ('blocked', 'needs_user', 'needs_external'):
            self._goal_notice(sid, '⏸ Objectif en pause (%s)%s' % (meta, ' — ' + reason if reason else '') +
                              '. /goal resume pour reprendre, /goal clear pour effacer.', state)
        elif (state or {}).get('status') == 'paused' and verdict == 'continue':
            self._goal_notice(sid, '⏸ Objectif en pause : budget de tours atteint (%d/%d). /goal resume pour continuer.'
                              % (int(state.get('turns_used') or 0), int(state.get('max_turns') or 0)), state)
        elif reason:
            self._goal_notice(sid, '⏸ Objectif en pause : ' + reason + '. /goal resume pour reprendre.', state)

    # -- commandes ----------------------------------------------------------
    def command(self, sid, text):
        name = text.strip().split()[0].lstrip('/').lower()
        if name == 'stop':
            self._goal_epoch[sid] = self._goal_epoch.get(sid, 0) + 1   # Stop annule aussi une relance d'objectif en attente
            run_id = (self._live.get(sid) or {}).get('run_id')
            if not run_id:
                return {'ok': True, 'kind': 'info', 'text': 'Aucun tour en cours.'}
            try:
                self.client.stop(run_id)
            except HermesError:
                return {'ok': False, 'error': 'Interruption non confirmée ; vérifie le fil avant de renvoyer.'}
            return {'ok': True, 'kind': 'info', 'text': 'Interruption demandée sur le tour en cours.'}
        if name == 'goal':
            return self._goal_command(sid, text)
        if name in ('new', 'reset'):
            with self._lock, self._db() as c:
                cid = self._new_conv(c)
            return {'ok': True, 'kind': 'new', 'new_session_id': cid, 'text': 'Nouvelle conversation ouverte.'}
        parts = text.strip().split()
        cfg = self.settings()
        if name == 'status':
            live = self._live.get(sid) or {}
            return {'ok': True, 'kind': 'info', 'reasoning': cfg.get('reasoning', ''), 'text': 'Conversation %s · %s · modèle %s · raisonnement %s.' % (
                sid, 'un tour est en cours' if live.get('running') else 'inactive',
                cfg.get('model') or 'par défaut du profil', cfg.get('reasoning') or 'par défaut')}
        if name == 'reasoning':
            levels = ('none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'reset')
            if len(parts) == 1:
                return {'ok': True, 'kind': 'reasoning', 'current': cfg.get('reasoning', ''), 'levels': ['low', 'medium', 'high', 'xhigh', 'reset']}
            lvl = parts[1].lower()
            if lvl not in levels:
                return {'ok': False, 'error': 'Niveau inconnu. Valeurs : low, medium, high, xhigh, reset.'}
            self._set('reasoning', '' if lvl == 'reset' else lvl)
            return {'ok': True, 'kind': 'info', 'text': 'Raisonnement : %s (dès le prochain message).' % ('par défaut' if lvl == 'reset' else lvl)}
        if name == 'model':
            if len(parts) == 1:
                if self.lister:
                    return self.lister(sid, text)
                return {'ok': True, 'kind': 'info', 'text': 'Modèle actuel : %s.' % (cfg.get('model') or 'par défaut du profil')}
            arg = parts[1]
            provider = ''
            if '--provider' in parts and parts.index('--provider') + 1 < len(parts):
                provider = parts[parts.index('--provider') + 1]
            if provider and not re.fullmatch(r'[A-Za-z0-9_.-]{2,64}', provider):
                return {'ok': False, 'error': 'Fournisseur invalide.'}
            if arg.lower() == 'reset' and self.resolver:
                arg = 'astra'
            if arg.lower() == 'reset':
                self._set('model', ''); self._set('provider', '')
                return {'ok': True, 'kind': 'info', 'text': 'Modèle : par défaut du profil (dès le prochain message).'}
            if self.resolver:
                try:
                    arg, provider = self.resolver(arg, provider)
                except ValueError as exc:
                    return {'ok': False, 'error': str(exc)[:300]}
            if not re.fullmatch(r'[A-Za-z0-9_.:/@-]{2,120}', arg or ''):
                return {'ok': False, 'error': 'Nom de modèle invalide.'}
            self._set('model', arg); self._set('provider', provider)
            return {'ok': True, 'kind': 'info', 'text': 'Modèle : %s%s (dès le prochain message).' % (arg, ' · ' + provider if provider else '')}
        if name == 'seuil':
            if not self.tasks:
                return {'ok': False, 'error': 'Tâches de fond indisponibles.'}
            if len(parts) == 1:
                return {'ok': True, 'kind': 'info', 'text': 'Seuil de point d\'étape : %.2f $ par tâche. /seuil <dollars> pour le changer.' % self.tasks.threshold()}
            try:
                v = self.tasks.set_threshold(parts[1])
            except ValueError as exc:
                return {'ok': False, 'error': str(exc)}
            return {'ok': True, 'kind': 'info', 'text': 'Seuil de point d\'étape : %.2f $ par tâche.' % v}
        if name == 'help':
            return {'ok': True, 'kind': 'info', 'text': HELP_TEXT}
        return {'ok': False, 'error': '/%s n’est pas pris en charge par cette instance (réglage côté serveur).' % name}


class closing_ctx:
    """sqlite3 : commit à la sortie puis fermeture (la fermeture native n'est pas faite par `with`)."""
    def __init__(self, conn): self.conn = conn
    def __enter__(self): return self.conn
    def __exit__(self, et, ev, tb):
        try:
            if et is None: self.conn.commit()
            else: self.conn.rollback()
        finally:
            self.conn.close()
        return False
