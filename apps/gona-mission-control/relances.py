"""Relances de devis (GONA personnelle) : même règles que l'Agent Core Atlas, données séparées.

Règles (ADR 0011 d'Atlas, portées ici) :
- Un devis arrivé à son échéance n'est proposé que si on SAIT qu'aucune réponse n'est arrivée.
  Source de réponses absente, en échec ou périmée = « inconnu » = pas de relance (« à vérifier »).
- L'adresse vient du dossier du devis, telle quelle. Jamais déduite d'un nom.
- Plusieurs contacts (ou homonymes) : l'humain choisit. Adresse manquante ou invalide : blocage.
- Rien ne part ici : on prépare un texte, jamais un envoi. Aucun accès à Atlas ni à ses données.
- Signal spontané : la proposition est annoncée dans la conversation (messages `notice`, clé de source unique
  par proposition = jamais de doublon, même après redémarrage). Pas de signal dans le doute.

Stockage : `relances.db` (fichier propre à GONA, jamais partagé). Source de réponses : lecture seule de la
messagerie par une commande externe (voir `CommandSource`) ; sans elle, seule la confirmation humaine (24 h) lève le doute.
"""
import json
import re
import sqlite3
import subprocess
import threading
import time
from contextlib import closing
from datetime import datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo('Europe/Paris')
FEED_MAX_AGE_S = 3 * 3600          # un flux de réponses plus vieux ne prouve plus l'absence
ATTEST_MAX_AGE_S = 24 * 3600       # confirmation humaine « aucune réponse reçue »
SYNC_EVERY_S = 600
RETRY_EVERY_S = 120               # une relance attend une preuve : on relit plus vite tant qu'elle manque
SCAN_EVERY_S = 15
MAX_SNOOZE_DAYS = 60
ADDRESS = re.compile(r'^[^\s@,;<>"]+@[^\s@,;<>"]+\.[^\s@,;<>"]+$')
GENERIC_DOMAINS = {'gmail.com', 'googlemail.com', 'yahoo.fr', 'yahoo.com', 'outlook.com', 'outlook.fr', 'hotmail.com',
                   'hotmail.fr', 'orange.fr', 'free.fr', 'wanadoo.fr', 'sfr.fr', 'icloud.com', 'live.fr', 'laposte.net'}
LABELS = {'proposee': 'Relance proposée', 'a_verifier': 'Réponse non vérifiable', 'reportee': 'Reportée',
          'preparee': 'Texte prêt (rien n’est envoyé)', 'reponse_recue': 'Le client a répondu : aucune relance'}

SCHEMA = """
create table if not exists quotes(id integer primary key, ref text not null unique, client text not null, subject text not null,
  sent_at real not null, follow_at real not null, attested_at real, fictif integer not null default 0, created real not null);
create table if not exists contacts(id integer primary key, quote_id integer not null references quotes(id), name text not null, email text);
create table if not exists replies(id integer primary key, quote_id integer not null references quotes(id), received_at real not null,
  sender text not null, source text not null, unique(quote_id, received_at, sender));
create table if not exists feeds(source text primary key, synced_at real not null, ok integer not null, detail text);
create table if not exists followups(id integer primary key, quote_id integer not null unique references quotes(id),
  status text not null check(status in ('proposee','a_verifier','reportee','preparee','reponse_recue')),
  snooze_until real, contact_id integer, cycle integer not null default 0, draft_to text, draft_subject text, draft_body text,
  created real not null, updated real not null);
create table if not exists audit(id integer primary key, ts real not null, action text not null, detail text not null);
"""


class RelanceError(ValueError):
    """Erreur montrable à l'utilisateur (code HTTP dans `status`)."""

    def __init__(self, message, status=400, extra=None):
        super().__init__(message)
        self.status, self.extra = status, extra or {}


class Persist(RelanceError):
    """Refus qui doit tout de même enregistrer le changement d'état déjà fait (ex. relance annulée car réponse reçue)."""


def mailbox(value):
    value = str(value or '').strip()
    if not ADDRESS.match(value) or len(value) > 254:
        raise RelanceError('adresse courriel invalide (adresse exacte requise)', 422)
    return value


def normalize(name):
    return ' '.join((name or '').casefold().split())


def domain(address):
    return address.rsplit('@', 1)[-1].lower() if '@' in address else ''


def sender_matches(sender, address):
    """Même adresse, ou même domaine d'entreprise (un collègue qui répond compte) ; jamais un domaine de messagerie grand public."""
    s, a = sender.strip().lower(), address.strip().lower()
    return s == a or (domain(s) == domain(a) and domain(a) not in GENERIC_DOMAINS and domain(a) != '')


class CommandSource:
    """Source de réponses en lecture seule : une commande externe, jamais d'écriture chez la messagerie.

    Entrée stdin : {"since": ts, "addresses": [...]}. Sortie JSON :
    {"ok": bool, "detail": str, "messages": [{"from": adresse, "received_at": ts}]}.
    `ok` n'est vrai que si TOUTES les boîtes ont répondu : une boîte muette peut cacher la réponse.
    """
    name = 'messagerie'

    def __init__(self, argv, timeout=180):
        self.argv, self.timeout = list(argv), timeout

    def fetch(self, since, addresses):
        try:
            done = subprocess.run(self.argv, input=json.dumps({'since': since, 'addresses': addresses}), capture_output=True,
                                  text=True, timeout=self.timeout)
            out = json.loads(done.stdout)
            if done.returncode or not isinstance(out, dict):
                return {'ok': False, 'detail': 'lecture impossible', 'messages': []}
            return {'ok': bool(out.get('ok')), 'detail': str(out.get('detail', ''))[:200],
                    'messages': [m for m in out.get('messages', []) if isinstance(m, dict)]}
        except (OSError, ValueError, subprocess.SubprocessError):
            return {'ok': False, 'detail': 'lecture impossible', 'messages': []}


class Relances:
    def __init__(self, backend, db_path, source=None, now=time.time, feed_max_age=FEED_MAX_AGE_S, attest_max_age=ATTEST_MAX_AGE_S,
                 sync_every=SYNC_EVERY_S, retry_every=RETRY_EVERY_S):
        self.be, self.path, self.source, self.now = backend, str(db_path), source, now
        self.feed_max_age, self.attest_max_age = feed_max_age, attest_max_age
        self.sync_every, self.retry_every = sync_every, retry_every
        self._lock = threading.RLock()
        self._last_scan = self._last_sync = 0.0
        with self._db() as c:
            c.executescript(SCHEMA)

    # -- base -----------------------------------------------------------------
    def _db(self):
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        c.execute('pragma foreign_keys=on')
        return closing_tx(c)

    def audit(self, c, action, detail):
        c.execute('insert into audit(ts,action,detail) values(?,?,?)', (self.now(), action, detail))

    # -- dossier ------------------------------------------------------------
    def add_quote(self, ref, client, subject, sent_at, follow_at, contacts, fictif=False):
        ref, client, subject = (str(x or '').strip() for x in (ref, client, subject))
        if not ref or not client or not subject or max(len(ref), len(client), len(subject)) > 300:
            raise RelanceError('référence, client et objet obligatoires', 422)
        try:
            sent_at, follow_at = float(sent_at), float(follow_at)
        except (TypeError, ValueError):
            raise RelanceError('dates invalides', 422) from None
        if not isinstance(contacts, list) or not 1 <= len(contacts) <= 20:
            raise RelanceError('contacts : au moins un contact (20 au plus)', 422)
        rows = []
        for item in contacts:
            name = str((item or {}).get('nom', '')).strip() if isinstance(item, dict) else ''
            if not name or len(name) > 200:
                raise RelanceError('contact : nom manquant', 422)
            mail = (item.get('courriel') or '').strip()
            if mail:
                try:
                    mail = mailbox(mail)
                except RelanceError:
                    raise RelanceError('contact « %s » : adresse courriel invalide (adresse exacte requise)' % name, 422) from None
            rows.append((name, mail or None))
        with self._lock, self._db() as c:
            try:
                qid = c.execute('insert into quotes(ref,client,subject,sent_at,follow_at,fictif,created) values(?,?,?,?,?,?,?)',
                                (ref, client, subject, sent_at, follow_at, 1 if fictif else 0, self.now())).lastrowid
            except sqlite3.IntegrityError:
                raise RelanceError('ce devis existe déjà', 409) from None
            for name, mail in rows:
                c.execute('insert into contacts(quote_id,name,email) values(?,?,?)', (qid, name, mail))
            self.audit(c, 'devis_ajoute', ref)
        return qid

    # -- état des réponses ----------------------------------------------------------
    def _fresh_feed(self, c, since):
        return c.execute('select 1 from feeds where ok=1 and synced_at>=?', (since,)).fetchone() is not None

    def reply_state(self, c, q):
        """('recue', ligne) | ('aucune', None) | ('inconnu', None). « aucune » exige une preuve récente d'absence."""
        rep = c.execute('select * from replies where quote_id=? and received_at>=? order by received_at desc limit 1',
                        (q['id'], q['sent_at'])).fetchone()
        if rep:
            return 'recue', rep
        now = self.now()
        if self._fresh_feed(c, now - self.feed_max_age) or (q['attested_at'] is not None and q['attested_at'] >= now - self.attest_max_age):
            return 'aucune', None
        return 'inconnu', None

    def sync_replies(self, force=False):
        """Lit la messagerie (lecture seule) pour les devis ouverts. Un échec n'écrit aucune preuve d'absence."""
        if self.source is None:
            return {'configure': False}
        with self._lock, self._db() as c:
            now = self.now()
            quotes = c.execute("select q.* from quotes q left join followups f on f.quote_id=q.id "
                               "where (f.status is null or f.status in ('proposee','a_verifier','reportee','preparee')) "
                               "and q.follow_at<=?", (now + 86400,)).fetchall()
            if not quotes:
                return {'configure': True, 'devis': 0}
            contacts = {q['id']: [r['email'] for r in c.execute('select email from contacts where quote_id=? and email is not null', (q['id'],))]
                        for q in quotes}
            addresses = sorted({a for v in contacts.values() for a in v})
            since = min(q['sent_at'] for q in quotes)
        res = self.source.fetch(since, addresses) if addresses else {'ok': True, 'detail': 'aucune adresse', 'messages': []}
        with self._lock, self._db() as c:
            if res['ok']:
                for q in quotes:
                    for m in res['messages']:
                        sender, ts = str(m.get('from', '')), m.get('received_at')
                        if not isinstance(ts, (int, float)) or ts < q['sent_at']:
                            continue
                        if any(sender_matches(sender, a) for a in contacts[q['id']]):
                            c.execute('insert or ignore into replies(quote_id,received_at,sender,source) values(?,?,?,?)',
                                      (q['id'], float(ts), sender[:200], getattr(self.source, 'name', 'source')))
            c.execute('insert into feeds(source,synced_at,ok,detail) values(?,?,?,?) on conflict(source) do update set '
                      'synced_at=case when excluded.ok=1 then excluded.synced_at else feeds.synced_at end, ok=excluded.ok, detail=excluded.detail',
                      (getattr(self.source, 'name', 'source'), self.now(), 1 if res['ok'] else 0, res['detail']))
        self._last_sync = self.now()
        return {'configure': True, 'devis': len(quotes), 'ok': res['ok']}

    # -- vues --------------------------------------------------------------------
    def _contacts(self, c, qid):
        rows = c.execute('select * from contacts where quote_id=? order by id', (qid,)).fetchall()
        names = [normalize(r['name']) for r in rows]
        return [{'id': r['id'], 'nom': r['name'], 'courriel': r['email'], 'homonyme': names.count(normalize(r['name'])) > 1} for r in rows]

    def _view(self, c, q):
        fu = c.execute('select * from followups where quote_id=?', (q['id'],)).fetchone()
        contacts = self._contacts(c, q['id'])
        state, rep = self.reply_state(c, q)
        out = {'id': q['id'], 'ref': q['ref'], 'client': q['client'], 'objet': q['subject'], 'envoye_le': q['sent_at'],
               'relance_le': q['follow_at'], 'fictif': bool(q['fictif']), 'contacts': contacts,
               'reponse': {'etat': state, 'recue_le': rep['received_at'] if rep else None, 'de': rep['sender'] if rep else None},
               'relance': None}
        if fu:
            status = fu['status']
            blocage = 'adresse manquante' if status == 'proposee' and not any(x['courriel'] for x in contacts) else None
            actions = {'proposee': ['preparer', 'reporter'] if not blocage else ['reporter'], 'a_verifier': ['confirmer', 'reporter'],
                       'reportee': ['reporter']}.get(status, [])
            out['relance'] = {'id': fu['id'], 'statut': status, 'libelle': LABELS[status], 'actions': actions, 'blocage': blocage,
                              'choix_obligatoire': len(contacts) > 1, 'reporte_jusqu_au': fu['snooze_until'],
                              'brouillon': ({'a': fu['draft_to'], 'objet': fu['draft_subject'], 'corps': fu['draft_body']}
                                            if status == 'preparee' else None)}
        return out

    def snapshot(self):
        with self._db() as c:
            quotes = [self._view(c, q) for q in c.execute('select * from quotes order by follow_at, id').fetchall()]
            feed = c.execute('select * from feeds order by synced_at desc limit 1').fetchone()
        todo = sum(1 for q in quotes if q['relance'] and q['relance']['statut'] in ('proposee', 'a_verifier'))
        return {'devis': quotes, 'a_traiter': todo, 'source': {'configuree': self.source is not None,
                'derniere_lecture': feed['synced_at'] if feed else None, 'ok': bool(feed['ok']) if feed else None}}

    # -- passage périodique --------------------------------------------------------
    def scan(self):
        stats = {'proposees': 0, 'a_verifier': 0, 'reponses': 0, 'signaux': 0}
        wanted_by_state = {'recue': 'reponse_recue', 'aucune': 'proposee', 'inconnu': 'a_verifier'}
        notices = []
        with self._lock, self._db() as c:
            now = self.now()
            for q in c.execute('select * from quotes where follow_at<=? order by follow_at,id', (now,)).fetchall():
                state, _ = self.reply_state(c, q)
                wanted = wanted_by_state[state]
                fu = c.execute('select * from followups where quote_id=?', (q['id'],)).fetchone()
                if fu is None:
                    c.execute('insert or ignore into followups(quote_id,status,cycle,created,updated) values(?,?,?,?,?)',
                              (q['id'], wanted, 1 if wanted == 'proposee' else 0, now, now))
                    self.audit(c, 'relance_' + wanted, q['ref'])
                    stats[{'proposee': 'proposees', 'a_verifier': 'a_verifier', 'reponse_recue': 'reponses'}[wanted]] += 1
                    continue
                status = fu['status']
                if status == 'reponse_recue':
                    continue
                if status == 'preparee':
                    if state == 'recue':  # le client a répondu : le texte préparé n'a plus de raison d'être
                        c.execute("update followups set status='reponse_recue', draft_to=null, draft_subject=null, draft_body=null, updated=? where id=?", (now, fu['id']))
                        self.audit(c, 'relance_annulee_reponse', q['ref'])
                        stats['reponses'] += 1
                    continue
                if status == 'reportee' and (fu['snooze_until'] or 0) > now:
                    if state == 'recue':
                        c.execute("update followups set status='reponse_recue', updated=? where id=?", (now, fu['id']))
                        self.audit(c, 'relance_reponse_recue', q['ref'])
                        stats['reponses'] += 1
                    continue
                if wanted != status:
                    cycle = fu['cycle'] + (1 if wanted == 'proposee' else 0)
                    c.execute('update followups set status=?, snooze_until=null, cycle=?, updated=? where id=?', (wanted, cycle, now, fu['id']))
                    self.audit(c, 'relance_' + wanted, q['ref'])
                    stats[{'proposee': 'proposees', 'a_verifier': 'a_verifier', 'reponse_recue': 'reponses'}[wanted]] += 1
            # signal spontané : une relance proposée ET prouvée sans réponse, une fois par cycle
            for fu in c.execute("select f.*, q.ref, q.client, q.sent_at, q.fictif, q.id qid from followups f join quotes q on q.id=f.quote_id "
                                "where f.status='proposee'").fetchall():
                q = c.execute('select * from quotes where id=?', (fu['qid'],)).fetchone()
                if self.reply_state(c, q)[0] != 'aucune':
                    continue
                notices.append({'source': 'relance%s:%d:%d' % ('-recette' if fu['fictif'] else '', fu['id'], fu['cycle']),
                                'text': self.signal_text(c, q), 'state': 'waiting',
                                'ref': {'type': 'relance', 'id': fu['id'], 'devis': q['ref'], 'state': 'waiting',
                                        **({'recette': True} if fu['fictif'] else {})}})
        if notices:
            stats['signaux'] = self.be.commit_feed(notices, {})
        self._last_scan = self.now()
        return stats

    def signal_text(self, c, q):
        contacts = self._contacts(c, q['id'])
        sent = datetime.fromtimestamp(q['sent_at'], TZ).strftime('%d/%m/%Y')
        head = '**📬 Relance à proposer** · devis %s (%s), envoyé le %s : aucune réponse reçue (vérifié).' % (q['ref'], q['client'], sent)
        if not any(x['courriel'] for x in contacts):
            body = 'Blocage : adresse manquante au dossier. Complète le dossier, aucune adresse n’est devinée.'
        elif len(contacts) > 1:
            body = 'Plusieurs contacts au dossier : tu dois choisir le destinataire. ' + ' / '.join(
                '%s <%s>' % (x['nom'], x['courriel'] or 'adresse manquante') for x in contacts) + '.'
        else:
            body = 'Destinataire du dossier : %s <%s>.' % (contacts[0]['nom'], contacts[0]['courriel'])
        return head + '\n' + body + '\nOuvre « Relances » pour préparer le texte ou reporter. Rien n’est envoyé.'

    def needs_proof(self):
        """Vrai si un devis arrivé à échéance attend une preuve de (non-)réponse."""
        with self._db() as c:
            now = self.now()
            for q in c.execute("select q.* from quotes q left join followups f on f.quote_id=q.id where q.follow_at<=? and "
                               "(f.status is null or f.status in ('proposee','a_verifier','reportee','preparee'))", (now,)):
                if self.reply_state(c, q)[0] == 'inconnu':
                    return True
        return False

    def tick(self):
        """Appelé par la boucle de fond : lecture des réponses (10 min) puis détection (30 s). Ne lève jamais."""
        now = self.now()
        try:
            if self.source is not None and (now - self._last_sync >= self.sync_every
                                            or (now - self._last_sync >= self.retry_every and self.needs_proof())):
                self.sync_replies()
            if now - self._last_scan >= SCAN_EVERY_S:
                self.scan()
        except Exception:
            pass

    # -- gestes humains ------------------------------------------------------------
    def _followup(self, c, fid):
        fu = c.execute('select * from followups where id=?', (fid,)).fetchone()
        if fu is None:
            raise RelanceError('relance inconnue', 404)
        return fu, c.execute('select * from quotes where id=?', (fu['quote_id'],)).fetchone()

    def confirm(self, quote_id):
        with self._lock, self._db() as c:
            q = c.execute('select * from quotes where id=?', (quote_id,)).fetchone()
            if q is None:
                raise RelanceError('devis inconnu', 404)
            if c.execute('select 1 from replies where quote_id=? and received_at>=?', (quote_id, q['sent_at'])).fetchone():
                raise RelanceError('le client a déjà répondu', 409)
            c.execute('update quotes set attested_at=? where id=?', (self.now(), quote_id))
            self.audit(c, 'aucune_reponse_confirmee', q['ref'])
        self.scan()
        return {'ok': True}

    def declare_reply(self, quote_id):
        with self._lock, self._db() as c:
            q = c.execute('select * from quotes where id=?', (quote_id,)).fetchone()
            if q is None:
                raise RelanceError('devis inconnu', 404)
            c.execute('insert or ignore into replies(quote_id,received_at,sender,source) values(?,?,?,?)',
                      (quote_id, max(self.now(), q['sent_at']), 'déclarée par toi', 'humain'))
            self.audit(c, 'reponse_declaree', q['ref'])
        self.scan()
        return {'ok': True}

    def prepare(self, fid, contact_id=None, sender_name='Thibaud'):
        if self.source is not None:
            self.sync_replies()          # une réponse a pu arriver depuis le dernier passage
        with self._lock, self._db() as c:
            fu, q = self._followup(c, fid)
            now = self.now()
            if fu['status'] == 'preparee':
                return {'ok': True, 'deja_fait': True}      # rejouer le geste ne crée rien de plus
            if fu['status'] == 'reponse_recue':
                raise RelanceError('le client a déjà répondu : aucune relance', 409)
            state, _ = self.reply_state(c, q)
            if state == 'recue':
                c.execute("update followups set status='reponse_recue', updated=? where id=?", (now, fid))
                self.audit(c, 'relance_reponse_recue', q['ref'])
                raise Persist('le client a répondu : relance annulée', 409)
            if state == 'inconnu':
                c.execute("update followups set status='a_verifier', updated=? where id=? and status='proposee'", (now, fid))
                raise Persist('réponse du client non vérifiable (source absente ou périmée) : vérifie ta boîte puis confirme '
                              '« aucune réponse reçue »', 409)
            if fu['status'] == 'reportee' and (fu['snooze_until'] or 0) > now:
                raise RelanceError('relance reportée : elle reviendra à la date choisie', 409)
            contacts = self._contacts(c, q['id'])
            if not contacts:
                raise RelanceError('adresse manquante : aucun contact dans le dossier du devis', 422)
            if len(contacts) > 1 and contact_id in (None, ''):
                raise RelanceError('choix du destinataire obligatoire : plusieurs contacts au dossier', 422, {'contacts': contacts})
            if contact_id in (None, ''):
                chosen = contacts[0]
            else:
                try:
                    chosen = next((x for x in contacts if x['id'] == int(contact_id)), None)
                except (TypeError, ValueError):
                    chosen = None
                if chosen is None:
                    raise RelanceError('ce contact n’appartient pas à ce devis', 422)
            if not chosen['courriel']:
                raise RelanceError('adresse manquante pour « %s » : complète le dossier, aucune adresse n’est devinée' % chosen['nom'], 422)
            to = mailbox(chosen['courriel'])
            sent = datetime.fromtimestamp(q['sent_at'], TZ).strftime('%d/%m/%Y')
            body = ('Bonjour %s,\n\nJe me permets de revenir vers vous au sujet de notre devis %s du %s (%s).\n'
                    'Avez-vous pu en prendre connaissance ? Je reste disponible pour répondre à vos questions ou ajuster la '
                    'proposition.\n\nBien cordialement,\n%s' % (chosen['nom'], q['ref'], sent, q['subject'], sender_name))
            done = c.execute("update followups set status='preparee', contact_id=?, snooze_until=null, draft_to=?, draft_subject=?, "
                             "draft_body=?, updated=? where id=? and status in ('proposee','a_verifier','reportee')",
                             (chosen['id'], to, 'Relance du devis ' + q['ref'], body, now, fid)).rowcount
            if done != 1:
                raise RelanceError('la relance n’est plus disponible', 409)
            self.audit(c, 'relance_preparee', q['ref'])
        return {'ok': True, 'deja_fait': False, 'brouillon': {'a': to, 'objet': 'Relance du devis ' + q['ref'], 'corps': body}}

    def snooze(self, fid, days):
        if type(days) is not int or not 1 <= days <= MAX_SNOOZE_DAYS:
            raise RelanceError('jours : entier de 1 à %d' % MAX_SNOOZE_DAYS, 400)
        with self._lock, self._db() as c:
            fu, q = self._followup(c, fid)
            until = self.now() + days * 86400
            if c.execute("update followups set status='reportee', snooze_until=?, updated=? where id=? and status in "
                         "('proposee','a_verifier','reportee')", (until, self.now(), fid)).rowcount != 1:
                raise RelanceError('cette relance ne peut plus être reportée', 409)
            self.audit(c, 'relance_reportee', '%s %d j' % (q['ref'], days))
        return {'ok': True, 'reporte_jusqu_au': until}

    def purge_recette(self):
        """Supprime les dossiers FICTIFS de recette (et leurs lignes). Les vrais dossiers ne sont jamais touchés."""
        with self._lock, self._db() as c:
            ids = [r[0] for r in c.execute('select id from quotes where fictif=1')]
            for t in ('followups', 'replies', 'contacts'):
                c.execute('delete from %s where quote_id in (select id from quotes where fictif=1)' % t)
            c.execute('delete from quotes where fictif=1')
        return len(ids)


class closing_tx:
    """Transaction SQLite fermée à la sortie (valide si pas d'exception, sinon annule)."""

    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self.conn

    def __exit__(self, kind, *_):
        try:
            self.conn.rollback() if kind and not issubclass(kind, Persist) else self.conn.commit()
        finally:
            self.conn.close()
        return False
