"""Candidatures (GONA personnelle, espace PRIVÉ de Thibaud).

Principes (cadre posé par Thibaud, 14/12/2026) :
- Brouillon ≠ envoi confirmé ≠ dépôt sur un portail. Ce module n'ENVOIE JAMAIS : aucun SMTP, aucune API d'envoi.
  « Envoyé » et « déposé » ne s'écrivent que par une action humaine explicite (confirmation), jamais par l'import,
  jamais par la création d'un brouillon.
- Aucune adresse inventée : sans contact connu, on propose le lien du portail et un texte local éditable.
- Le vrai brouillon vit dans la boîte mail (IMAP, dossier Brouillons). La base ne garde qu'un pointeur : le contenu
  affiché est relu dans la boîte (« enregistrer puis rouvrir » = relecture réelle, pièce jointe comprise).
- Données personnelles : base SQLite dans DATA_DIR (jamais dans Git), sauvegardée avant import et chaque jour.
  Activation explicite (GONA_MC_CANDIDATURES=1) : absent = module inexistant (Atlas : code seul, aucune donnée).
- Import idempotent : une relance de l'import ne crée pas de doublon et n'écrase aucune modification humaine.
- Édition concurrente : chaque fiche porte une révision ; un enregistrement périmé est refusé (409) avec l'état courant.
"""
import base64
import csv
import email
import email.policy
import email.utils
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import time
from contextlib import closing
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo('Europe/Paris')
RELANCE_DELAI_JOURS = 7            # hypothèse : relance proposée 7 jours après l'envoi/dépôt confirmé (modifiable par fiche)
CV_MAX = 5 * 1024 * 1024
TEXT_MAX = 60000
BACKUPS_KEEP = 30
EN_COURS = ('depose', 'envoye', 'reponse', 'entretien')   # candidatures vivantes : parties, sans réponse finale (hors refus, abandon, brouillons, prêts)
STATUTS = ('a_etudier', 'pret', 'brouillon', 'depose', 'envoye', 'reponse', 'entretien', 'refus', 'abandon')
LIBELLES = {'a_etudier': 'À étudier', 'pret': 'Dossier prêt, non envoyé', 'brouillon': 'Brouillon mail (non envoyé)',
            'depose': 'Déposé sur le portail (confirmé)', 'envoye': 'Mail envoyé (confirmé)', 'reponse': 'Réponse reçue',
            'entretien': 'Entretien', 'refus': 'Refus', 'abandon': 'Abandonné'}
CANAUX = ('portail', 'mail', 'formulaire', 'approche', 'inconnu')
ADDRESS = re.compile(r'^[^\s@,;<>"]+@[^\s@,;<>"]+\.[^\s@,;<>"]+$')
# Champs modifiables par l'humain. Tout champ ainsi modifié est protégé contre l'import (liste `edites`).
EDITABLES = ('entreprise', 'poste', 'ville', 'contrat', 'lien', 'ref', 'canal', 'contact_nom', 'contact_email', 'notes',
             'lettre', 'cv_key', 'prochaine_action', 'prochaine_date', 'relance_prevue_le', 'entretien_le', 'reponse_le',
             'salaire', 'adequation')
IMPORTES = ('entreprise', 'poste', 'ville', 'contrat', 'lien', 'ref', 'canal', 'salaire', 'adequation', 'notes_import',
            'prochaine_action', 'prochaine_date', 'date_publication', 'verifie_le', 'dossier_rel', 'lettre', 'cv_key', 'flux')
DATES_TS = ('prochaine_date', 'relance_prevue_le', 'entretien_le', 'reponse_le')

SCHEMA = """
create table if not exists meta(k text primary key, v text not null);
create table if not exists dossiers(
  id integer primary key, cle text not null unique, source text not null default 'import', flux text,
  entreprise text not null, poste text not null, ville text, contrat text, lien text, ref text, canal text not null default 'inconnu',
  salaire text, adequation integer, date_publication text, verifie_le text,
  statut text not null default 'a_etudier', contact_nom text, contact_email text,
  notes text, notes_import text, lettre text, dossier_rel text, cv_key text,
  prochaine_action text, prochaine_date real, relance_prevue_le real,
  envoye_le real, depose_le real, reponse_le real, entretien_le real, derniere_relance_le real,
  edites text not null default '[]', rev integer not null default 1, archive integer not null default 0,
  cree real not null, maj real not null);
create table if not exists historique(
  id integer primary key, dossier_id integer not null references dossiers(id), ts real not null,
  genre text not null, texte text not null, acteur text not null default 'thibaud');
create table if not exists brouillons(
  id integer primary key, dossier_id integer not null references dossiers(id), genre text not null check(genre in ('candidature','relance')),
  box text not null, message_id text, folder text, destinataire text, objet text, cv_key text,
  local_objet text, local_corps text, etat text not null default 'ouvert' check(etat in ('ouvert','clos')),
  cree real not null, maj real not null);
create index if not exists idx_hist on historique(dossier_id, ts);
create index if not exists idx_brouillons on brouillons(dossier_id, genre, etat);
"""


class CandError(Exception):
    def __init__(self, message, status=400, **extra):
        super().__init__(message)
        self.status, self.extra = status, extra


def now():
    return time.time()


def day_ts(text):
    """'2026-12-15' -> timestamp midi Paris ; accepte aussi un nombre."""
    if text in (None, ''):
        return None
    if isinstance(text, (int, float)):
        return float(text)
    if isinstance(text, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', text):
        return datetime.strptime(text, '%Y-%m-%d').replace(hour=12, tzinfo=TZ).timestamp()
    if isinstance(text, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}', text):
        return datetime.strptime(text.replace('T', ' '), '%Y-%m-%d %H:%M').replace(tzinfo=TZ).timestamp()
    raise CandError('Date invalide (AAAA-MM-JJ attendu)')


def clean(value, n=2000):
    if value is None:
        return None
    value = str(value).replace('\x00', '').strip()
    return value[:n] or None


def canon_url(url):
    u = (url or '').strip().lower().split('#')[0]
    u = re.sub(r'^https?://(www\.)?', '', u).rstrip('/')
    return u


def cle_dossier(entreprise, poste, lien):
    base = canon_url(lien) if lien and lien.startswith('http') and 'linkedin.com' not in lien else \
        re.sub(r'\W+', ' ', ('%s|%s' % (entreprise, poste)).lower()).strip()
    return hashlib.sha1(base.encode()).hexdigest()[:16]


# --------------------------------------------------------------------------- boîtes mail


class MailError(CandError):
    pass


class FileMail:
    """Banc d'essai : « boîte » = un dossier de fichiers .eml. Aucune émission réseau, jamais."""
    folder = 'Brouillons (banc)'

    def __init__(self, root, address='moi@banc.invalid'):
        self.root, self.address = Path(root), address
        self.root.mkdir(parents=True, exist_ok=True)

    def from_addr(self, box):
        return self.address

    def _path(self, box, mid):
        return self.root / box / (hashlib.sha1(mid.encode()).hexdigest() + '.eml')

    def append(self, box, raw, mid):
        p = self._path(box, mid)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(raw)
        return self.folder

    def fetch(self, box, mid):
        p = self._path(box, mid)
        return p.read_bytes() if p.is_file() else None

    def delete(self, box, mid):
        p = self._path(box, mid)
        if p.is_file():
            p.unlink()


class ImapMail:
    """Vraie boîte, via le point d'accès unique `mail_hub.py` du profil (IMAP APPEND dans le dossier Brouillons).
    Le dossier et les identifiants restent dans le profil, jamais dans ce code. Aucun SMTP."""

    def __init__(self, hub_path, from_addr=''):
        self.hub_path = Path(hub_path)
        self._hub = None
        self._addr = {}
        self._from = from_addr or ''

    def _load(self):
        if self._hub is None:
            import importlib.util
            if not self.hub_path.is_file():
                raise MailError('Messagerie non branchée sur cette installation', 503)
            if importlib.util.find_spec('gi') is None:
                raise MailError('Messagerie indisponible (module système absent)', 503)
            spec = importlib.util.spec_from_file_location('mail_hub_cand', self.hub_path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            self._hub = mod
        return self._hub

    def _connect(self, box):
        hub = self._load()
        if box not in hub.BOXES:
            raise MailError('Boîte inconnue', 400)
        try:
            m = hub.connect(box)
        except Exception as e:
            raise MailError('Connexion à la boîte impossible (%s)' % type(e).__name__, 502)
        self._addr[box] = hub.ADDR.get(box) or self._from
        return m, hub.drafts_folder(m)

    def from_addr(self, box):
        if box not in self._addr:
            m, _ = self._connect(box)
            try:
                m.logout()
            except Exception:
                pass
        return self._addr.get(box, '')

    @staticmethod
    def _q(folder):
        return '"%s"' % folder if re.search(r'[\s]', folder) and not folder.startswith('"') else folder

    def append(self, box, raw, mid):
        import imaplib
        m, folder = self._connect(box)
        try:
            typ, _ = m.append(self._q(folder), '(\\Draft \\Seen)', imaplib.Time2Internaldate(time.time()), raw)
            if typ != 'OK':
                raise MailError('La boîte a refusé le brouillon', 502)
            return folder
        finally:
            try:
                m.logout()
            except Exception:
                pass

    def _uids(self, m, mid):
        typ, d = m.uid('SEARCH', None, 'HEADER', 'Message-ID', mid)
        return d[0].split() if typ == 'OK' and d and d[0] else []

    def fetch(self, box, mid):
        m, folder = self._connect(box)
        try:
            m.select(self._q(folder), readonly=True)
            uids = self._uids(m, mid)
            if not uids:
                return None
            typ, d = m.uid('FETCH', uids[-1], '(BODY.PEEK[])')
            return d[0][1] if typ == 'OK' and d and d[0] else None
        finally:
            try:
                m.logout()
            except Exception:
                pass

    def delete(self, box, mid):
        """Retire UNIQUEMENT l'ancienne version d'un brouillon créé ici (même Message-ID), jamais un autre message."""
        m, folder = self._connect(box)
        try:
            m.select(self._q(folder))
            uids = self._uids(m, mid)
            for u in uids:
                m.uid('STORE', u, '+FLAGS', '(\\Deleted)')
            caps = b' '.join(c if isinstance(c, bytes) else str(c).encode() for c in (getattr(m, 'capabilities', None) or ()))
            if uids and b'UIDPLUS' in caps.upper():
                m.uid('EXPUNGE', b','.join(uids))   # n'expulse que les UID visés ; sans UIDPLUS : simple drapeau \\Deleted
        finally:
            try:
                m.logout()
            except Exception:
                pass


# --------------------------------------------------------------------------- messages


def build_message(frm, to, subject, body, cv=None, cc=None, in_reply_to=None, others=(), dossier_id=None, genre='candidature'):
    msg = EmailMessage()
    msg['From'] = frm
    if to:
        msg['To'] = to
    if cc:
        msg['Cc'] = cc
    msg['Subject'] = subject or ''
    msg['Date'] = email.utils.formatdate(localtime=True)
    mid = email.utils.make_msgid(domain='gona.local')
    msg['Message-ID'] = mid
    if in_reply_to:
        msg['In-Reply-To'] = in_reply_to
        msg['References'] = in_reply_to
    msg['X-MC-Candidature'] = str(dossier_id or '')
    msg['X-MC-Genre'] = genre
    msg['X-Mailer'] = 'GONA Mission Control (brouillon)'
    msg.set_content(body or '', charset='utf-8')
    if cv:
        name, data = cv
        msg.add_attachment(data, maintype='application', subtype='pdf', filename=name)
        msg.get_payload()[-1]['X-MC-CV'] = '1'
    for name, ctype, data in others:
        mt, _, st = (ctype or 'application/octet-stream').partition('/')
        msg.add_attachment(data, maintype=mt, subtype=st or 'octet-stream', filename=name)
    return mid, msg.as_bytes(policy=email.policy.SMTP)


def parse_message(raw):
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    body_part = msg.get_body(preferencelist=('plain',))
    texte_converti = False
    if body_part is not None:
        body = body_part.get_content()
    else:
        h = msg.get_body(preferencelist=('html',))
        body = re.sub(r'<[^>]+>', '', h.get_content()) if h is not None else ''
        texte_converti = h is not None
    atts = []
    for i, part in enumerate(msg.iter_attachments()):
        data = part.get_payload(decode=True) or b''
        atts.append({'n': i, 'nom': part.get_filename() or 'sans-nom', 'type': part.get_content_type(), 'taille': len(data),
                     'sha256': hashlib.sha256(data).hexdigest(), 'cv': part.get('X-MC-CV') == '1', '_data': data})
    return {'message_id': msg['Message-ID'], 'de': str(msg['From'] or ''), 'a': str(msg['To'] or ''), 'cc': str(msg['Cc'] or ''),
            'objet': str(msg['Subject'] or ''), 'corps': body.replace('\r\n', '\n'), 'pieces': atts, 'texte_converti': texte_converti,
            'etag': hashlib.sha256(raw).hexdigest()[:24]}


def public_view(parsed):
    return dict({k: v for k, v in parsed.items() if k != 'pieces'},
                pieces=[{k: v for k, v in p.items() if k != '_data'} for p in parsed['pieces']])


# --------------------------------------------------------------------------- source documentaire (import)

URL = re.compile(r'https?://[^\s)>\]]+')


def _section(text, *titles):
    for t in titles:
        m = re.search(r'^##\s+' + t + r'[^\n]*\n(.*?)(?=^##\s|\Z)', text, re.S | re.M)
        if m:
            return m.group(1).strip()
    return None


def norm(s):
    s = (s or '').lower()
    for a, b in (('é', 'e'), ('è', 'e'), ('ê', 'e'), ('à', 'a'), ('ï', 'i'), ('î', 'i'), ('ô', 'o'), ('ç', 'c'), ('ù', 'u')):
        s = s.replace(a, b)
    return re.sub(r'[^a-z0-9]+', ' ', s).strip()


def _date_source(j, m, a=None, ref=None):
    """Jour/mois d'une cellule du suivi -> timestamp. Année absente : la plus proche de `ref` (par défaut aujourd'hui)."""
    ref = ref or datetime.now(TZ)
    an = int(a) if a else ref.year
    try:
        t = datetime(an, int(m), int(j), 12, tzinfo=TZ)
    except ValueError:
        return None
    if not a and (t - ref).days > 200:
        t = t.replace(year=an - 1)
    elif not a and (ref - t).days > 200:
        t = t.replace(year=an + 1)
    return t


def statut_depuis_source(statut_src, prochaine_action):
    """Lit la cellule « statut » du suivi (tracker.csv). Seuls « Déposé » et « Écarté » changent l'état ; le reste reste « prêt »/« à étudier »
    (jamais d'envoi inventé : une ligne « Déposé » porte la preuve ou la mention « déclaration utilisateur » dans son texte).
    Retourne {} si rien à déduire, sinon statut, depose_le, relance_prevue_le, preuve."""
    txt = (statut_src or '').strip()
    n = norm(txt)
    if n.startswith('depose'):
        out = {'statut': 'depose', 'preuve': txt}
        m = re.match(r'D[ée]pos[ée]e?\s+(\d{1,2})/(\d{2})(?:/(\d{4}))?(?:\D{0,4}(\d{1,2}):(\d{2}))?', txt, re.I)
        if m:
            t = _date_source(m.group(1), m.group(2), m.group(3))
            if t:
                if m.group(4):
                    t = t.replace(hour=int(m.group(4)), minute=int(m.group(5)))
                out['depose_le'] = t.timestamp()
                r = re.search(r'relance[^;]*?(\d{1,2})/(\d{2})(?:/(\d{4}))?', prochaine_action or '', re.I)
                if r:
                    rt = _date_source(r.group(1), r.group(2), r.group(3), ref=t)
                    if rt and rt > t:
                        out['relance_prevue_le'] = rt.timestamp()
        return out
    if n.startswith('ecarte') or n.startswith('refus'):
        return {'statut': 'abandon' if n.startswith('ecarte') else 'refus', 'preuve': txt}
    return {}


def parse_dossier_md(path):
    text = Path(path).read_text(encoding='utf-8', errors='replace')
    out = {'lien': None, 'ref': None, 'cv': None, 'lettre': None, 'canal': None}
    m = re.search(r'Lien(?: direct)?\s*:\s*(https?://[^\s)>\]]+)', text)
    out['lien'] = m.group(1) if m else None
    m = re.search(r'R[ée]f\.?\s*:\s*([A-Za-z0-9_\-/ ]{3,30}?)(?:\s*·|\n|$)', text)
    out['ref'] = m.group(1).strip() if m else None
    m = re.search(r'`([^`]*CV[^`]*\.pdf)`', text)
    out['cv'] = m.group(1) if m else None
    out['lettre'] = _section(text, r'Argumentaire / lettre', r'Lettre', r'Message')
    m = re.search(r'Canal\s*:\s*([^\n]+)', text)
    can = (m.group(1) if m else '').lower()
    out['canal'] = ('formulaire' if 'formulaire' in can else 'portail' if any(x in can for x in ('portail', 'workday', 'site carri', 'site employeur', 'page employeur'))
                    else 'approche' if 'approche' in can or 'linkedin' in can else None)
    return out


def importer_source(root):
    """Lit documents/emploi (tracker.csv, lettres/, interne-vague1/, CV *.pdf). Retourne (dossiers, cvs). Lecture seule."""
    root = Path(root)
    rows = []
    tr = root / 'tracker.csv'
    if tr.is_file():
        with tr.open(encoding='utf-8', newline='') as f:
            rows = list(csv.DictReader(f))
    mds = {}
    for sub in ('interne-vague1', 'lettres'):
        d = root / sub
        if d.is_dir():
            for p in sorted(d.glob('*.md')):
                mds[p] = parse_dossier_md(p)
    cvs = {}
    for p in sorted(root.rglob('*.pdf')):
        if 'backup' in str(p) or '_src' in p.parts or 'CV' not in p.name:
            continue
        cvs[hashlib.sha1(str(p.relative_to(root)).encode()).hexdigest()[:12]] = p
    out = []
    for r in rows:
        ent, poste, lien = (r.get('entreprise') or '').strip(), (r.get('poste') or '').strip(), (r.get('lien') or '').strip()
        if not ent or not poste:
            continue
        md = None
        for p, info in mds.items():
            if lien and info['lien'] and canon_url(info['lien']) == canon_url(lien):
                md = (p, info); break
        if md is None:
            words = norm(re.split(r'[(,\-–]', ent)[0]).split()
            toks = {words[0], ''.join(words[:2])} if words else set()
            for p, info in mds.items():
                stem = norm(p.stem).replace(' ', '')
                if any(len(t) >= 3 and re.match(r'^[a-z]\d?' + re.escape(t), stem) for t in toks):
                    md = (p, info); break
        statut_src = (r.get('statut') or '').lower()
        statut = 'pret' if ('prêt' in statut_src or 'pret' in statut_src) else 'a_etudier'
        etat_src = statut_depuis_source(r.get('statut'), r.get('prochaine_action'))
        if etat_src:
            statut = etat_src['statut']
        canal = (md[1]['canal'] if md and md[1]['canal'] else
                 'approche' if 'approche' in ent.lower() or 'linkedin' in lien else
                 'portail' if lien.startswith('http') else 'inconnu')
        cv_key = None
        if md and md[1]['cv']:
            for k, p in cvs.items():
                if p.name == md[1]['cv']:
                    cv_key = k
        elif md and md[0].parent.name == 'lettres':
            # anciennes lettres A*/B*/C* : la lettre de tête indique la famille de CV (A FDE EN, B Industrie IA, C Conseil IA)
            fam = re.match(r'^([ABC])\d', md[0].name)
            for k, p in cvs.items():
                if fam and ('_CV_%s_' % fam.group(1)) in p.name:
                    cv_key = k
        pa = (r.get('prochaine_action') or '').strip()
        pd = None
        m = re.search(r'(\d{1,2})(?:[–-]\d{1,2})?/(\d{2})(?!\d)', pa)
        if m and statut == 'pret':
            try:
                pd = datetime(2026, int(m.group(2)), int(m.group(1)), 12, tzinfo=TZ).timestamp()
            except ValueError:
                pd = None
        if etat_src.get('statut') == 'depose':
            pd = etat_src.get('relance_prevue_le')      # dossier parti : la prochaine action est la relance, pas une date d'avant-dépôt
        try:
            adq = int(float(r.get('adequation_1_5') or ''))
        except ValueError:
            adq = None
        out.append({'cle': cle_dossier(ent, poste, lien), 'flux': r.get('flux'), 'entreprise': ent, 'poste': poste,
                    'ville': (r.get('lieu_ou_teletravail') or '').strip(), 'contrat': (r.get('contrat') or '').strip(), 'lien': lien or None,
                    'ref': md[1]['ref'] if md else None, 'canal': canal, 'salaire': (r.get('salaire_affiche') or '').strip() or None,
                    'adequation': adq, 'date_publication': (r.get('date_publication') or '').strip() or None,
                    'verifie_le': (r.get('verifie_le') or '').strip() or None, 'statut': statut,
                    'depose_le': etat_src.get('depose_le'), 'relance_prevue_le': etat_src.get('relance_prevue_le'), 'preuve': etat_src.get('preuve'),
                    'prochaine_action': pa or None, 'prochaine_date': pd, 'notes_import': (r.get('notes') or '').strip() or None,
                    'dossier_rel': str(md[0].relative_to(root)) if md else None, 'lettre': md[1]['lettre'] if md else None, 'cv_key': cv_key})
    # Même offre publiée dans plusieurs villes / sous plusieurs liens = un seul dossier (entreprise + poste identiques).
    RANG = {'a_etudier': 0, 'pret': 1, 'abandon': 2, 'refus': 2, 'depose': 3}
    uniques, vus = [], {}
    # Même lien d'offre sous deux noms (ex. cabinet partenaire puis cabinet identifié) : même clé de dossier, la ligne la plus récente du suivi l'emporte.
    par_cle = {}
    for d in out:
        par_cle[d['cle']] = d
    out = [d for d in out if par_cle[d['cle']] is d]
    for d in out:
        k = (norm(d['entreprise']), norm(d['poste']))
        if k in vus:
            premier = uniques[vus[k]]
            autres = premier.setdefault('liens_doublons', [])
            if d['lien'] and d['lien'] != premier['lien']:
                autres.append(d['lien'])
            if RANG.get(d['statut'], 0) > RANG.get(premier['statut'], 0):
                for c in ('statut', 'depose_le', 'relance_prevue_le', 'preuve'):
                    premier[c] = d[c]
            continue
        vus[k] = len(uniques)
        uniques.append(d)
    for d in uniques:
        if d.get('liens_doublons'):
            d['notes_import'] = ((d['notes_import'] or '') + ' | Même offre, autres liens (fusionnés) : ' + ' ; '.join(d['liens_doublons'])).strip(' |')
    return uniques, cvs


# --------------------------------------------------------------------------- magasin


class Candidatures:
    # Profil du tableau : la classe fille Freelance (freelance.py) ne change que ces valeurs et la source d'import.
    DIRNAME, DBNAME = 'candidatures', 'candidatures.db'
    STATUTS, LIBELLES, EN_COURS = STATUTS, LIBELLES, EN_COURS
    EDITABLES, IMPORTES = EDITABLES, IMPORTES
    EXTRA_COLS = ()                    # colonnes ajoutées à la table dossiers (texte libre) par un tableau dérivé
    ACTIONS = {'envoi_confirme': 'envoye', 'depot_confirme': 'depose', 'reponse': 'reponse', 'entretien': 'entretien',
               'refus': 'refus', 'abandon': 'abandon', 'reouvrir': 'pret'}
    CONFIRMEES = ('envoi_confirme', 'depot_confirme')
    FINAUX = ('refus', 'abandon')       # dossiers clos : plus de relance
    REPONDUS = ('reponse', 'entretien')
    CV_REQUIS = True
    NOUN = 'Candidature'
    TXT_ENTRETIEN = 'Entretien prévu le %s.'
    TXT_ETAT = {'refus': 'Refus reçu.', 'abandon': 'Candidature abandonnée.'}
    TXT_CREATION = 'Candidature créée à la main.'
    def __init__(self, data_dir, source_dir=None, mail=None, box='yahoo', signature='', uploads=None, opener=None):
        self.dir = Path(data_dir) / self.DIRNAME
        self.dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.dir, 0o700)
        self.db_path = self.dir / self.DBNAME
        self.source = Path(source_dir) if source_dir else None
        self.mail, self.box, self.signature = mail, box, signature or ''
        self.uploads = Path(uploads) if uploads else self.dir / 'cv'
        self.uploads.mkdir(parents=True, exist_ok=True)
        self.opener = opener
        self.lock = threading.RLock()
        self.enabled = True
        with closing(self._db()) as db:
            db.executescript(SCHEMA)
            have = {r['name'] for r in db.execute('pragma table_info(dossiers)')}
            for col in self.EXTRA_COLS:
                if col not in have:
                    db.execute('alter table dossiers add column %s text' % col)
            db.commit()
        os.chmod(self.db_path, 0o600)
        self.backup('demarrage', daily=True)

    # -- base
    def _db(self):
        db = sqlite3.connect(self.db_path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute('pragma foreign_keys=on')
        return db

    def backup(self, why, daily=False):
        """Copie cohérente (API de sauvegarde SQLite) avant toute opération de masse ; au plus une par jour au démarrage."""
        bdir = self.dir / 'sauvegardes'
        bdir.mkdir(exist_ok=True)
        os.chmod(bdir, 0o700)
        stamp = datetime.now(TZ).strftime('%Y%m%d-%H%M%S')
        if daily and any(p.name.startswith(datetime.now(TZ).strftime('%Y%m%d')) for p in bdir.glob('*.db')):
            return None
        dest = bdir / ('%s-%s.db' % (stamp, re.sub(r'\W+', '-', why)[:30]))
        with closing(self._db()) as src, closing(sqlite3.connect(dest)) as dst:
            src.backup(dst)
        os.chmod(dest, 0o600)
        for old in sorted(bdir.glob('*.db'))[:-BACKUPS_KEEP]:
            old.unlink()
        return dest.name

    def _hist(self, db, did, genre, texte, acteur='thibaud'):
        db.execute('insert into historique(dossier_id, ts, genre, texte, acteur) values(?,?,?,?,?)', (did, now(), genre, texte[:1500], acteur))

    # -- vues
    def _resume(self, r, brouillons=0):
        d = dict(r)
        due = d['relance_prevue_le']
        d.pop('lettre', None); d.pop('notes_import', None)
        d['edites'] = json.loads(d['edites'])
        d['statut_libelle'] = self.LIBELLES.get(d['statut'], d['statut'])
        d['relance_echue'] = bool(due and due < now() and d['statut'] in ('envoye', 'depose') and not d['reponse_le'])
        d['brouillons_ouverts'] = brouillons
        d['contact_connu'] = bool(d['contact_email'])
        return d

    def liste(self):
        self.sync_source()
        with closing(self._db()) as db:
            rows = db.execute('select * from dossiers where archive=0 order by coalesce(adequation,0) desc, entreprise').fetchall()
            bro = dict(db.execute("select dossier_id, count(*) from brouillons where etat='ouvert' group by dossier_id").fetchall())
        ds = [self._resume(r, bro.get(r['id'], 0)) for r in rows]
        c = {s: 0 for s in self.STATUTS}
        for d in ds:
            c[d['statut']] += 1
        compteurs = dict(c, total=len(ds), en_cours=sum(d['statut'] in self.EN_COURS for d in ds), relances_echues=sum(d['relance_echue'] for d in ds),
                         non_envoyes=sum(d['statut'] in ('pret', 'brouillon') for d in ds),
                         actions=sum(1 for d in ds if d['prochaine_action'] and d['statut'] not in ('refus', 'abandon')))
        prochaines = sorted((d for d in ds if d['statut'] not in ('refus', 'abandon', 'a_etudier') and (d['prochaine_date'] or d['relance_echue'])),
                            key=lambda d: d['prochaine_date'] or d['relance_prevue_le'] or 0)[:8]
        return {'dossiers': ds, 'compteurs': compteurs, 'statuts': [{'id': s, 'libelle': self.LIBELLES[s]} for s in self.STATUTS],
                'prochaines': [{'id': d['id'], 'entreprise': d['entreprise'], 'poste': d['poste'], 'action': d['prochaine_action'],
                                'date': d['prochaine_date'] or d['relance_prevue_le'], 'echue': d['relance_echue']} for d in prochaines],
                'messagerie': {'boite': self.box, 'branchee': self.mail is not None},
                'source': {'configuree': bool(self.source and self.source.is_dir())}, 'maintenant': now()}

    def fiche(self, did):
        with closing(self._db()) as db:
            r = db.execute('select * from dossiers where id=?', (did,)).fetchone()
            if not r:
                raise CandError(self.NOUN + ' introuvable', 404)
            hist = [dict(h) for h in db.execute('select ts, genre, texte, acteur from historique where dossier_id=? order by ts desc, id desc', (did,))]
            bro = [dict(b) for b in db.execute('select * from brouillons where dossier_id=? order by id desc', (did,))]
        d = dict(r)
        d['edites'] = json.loads(d['edites'])
        d['statut_libelle'] = self.LIBELLES.get(d['statut'], d['statut'])
        d['contact_connu'] = bool(d['contact_email'])
        d['relance_echue'] = bool(d['relance_prevue_le'] and d['relance_prevue_le'] < now() and d['statut'] in ('envoye', 'depose') and not d['reponse_le'])
        d['historique'], d['brouillons'] = hist, bro
        d['cv'] = self.cv_info(d['cv_key'])
        d['peut_relancer'], d['raison_relance'] = self._peut_relancer(d)
        d['dossier_fichier'] = bool(d['dossier_rel'])
        return d

    # -- cv
    def cv_liste(self):
        out = {}
        if self.source and self.source.is_dir():
            for p in sorted(self.source.rglob('*.pdf')):
                if 'backup' in str(p) or '_src' in p.parts or 'CV' not in p.name:
                    continue
                out[hashlib.sha1(str(p.relative_to(self.source)).encode()).hexdigest()[:12]] = (p, 'dossier')
        for p in sorted(self.uploads.glob('*.pdf')):
            out['u' + hashlib.sha1(p.name.encode()).hexdigest()[:11]] = (p, 'importé')
        return out

    def cv_path(self, key):
        item = self.cv_liste().get(key or '')
        if not item:
            raise CandError('CV introuvable', 404)
        return item[0]

    def cv_info(self, key):
        if not key:
            return None
        item = self.cv_liste().get(key)
        if not item:
            return {'key': key, 'absent': True}
        p = item[0]
        return {'key': key, 'nom': p.name, 'taille': p.stat().st_size, 'origine': item[1]}

    def cv_catalogue(self):
        return [{'key': k, 'nom': p.name, 'taille': p.stat().st_size, 'origine': o, 'modifie': p.stat().st_mtime}
                for k, (p, o) in self.cv_liste().items()]

    def cv_import(self, nom, data_b64):
        try:
            data = base64.b64decode(data_b64 or '', validate=True)
        except Exception:
            raise CandError('Fichier illisible')
        if not data.startswith(b'%PDF-') or b'%%EOF' not in data[-2048:]:
            raise CandError('PDF valide requis')
        if len(data) > CV_MAX:
            raise CandError('CV trop gros (5 Mo max)', 413)
        stem = re.sub(r'[^A-Za-z0-9._-]+', '_', Path(nom or 'CV').stem)[:60] or 'CV'
        name = '%s_%s.pdf' % (stem if 'CV' in stem else 'CV_' + stem, hashlib.sha1(data).hexdigest()[:8])
        (self.uploads / name).write_bytes(data)
        return {'key': 'u' + hashlib.sha1(name.encode()).hexdigest()[:11], 'nom': name}

    def _cv_piece(self, key):
        if not key:
            return None
        p = self.cv_path(key)
        data = p.read_bytes()
        if not data.startswith(b'%PDF-') or len(data) > CV_MAX:
            raise CandError('CV invalide (PDF ≤ 5 Mo)')
        return p.name, data

    # -- import idempotent
    def _source_sig(self):
        tr = self.source / 'tracker.csv' if self.source else None
        if not tr or not tr.is_file():
            return None
        st = tr.stat()
        return '%d:%d' % (st.st_mtime_ns, st.st_size)

    def _meta_set(self, db, k, v):
        db.execute('insert into meta(k, v) values(?, ?) on conflict(k) do update set v=excluded.v', (k, v))

    def sync_source(self):
        """Resynchronise avec le suivi (tracker.csv) dès qu'il a changé : plus d'import manuel à penser. Sans effet si rien n'a bougé."""
        sig = self._source_sig()
        if sig is None:
            return None
        with closing(self._db()) as db:
            r = db.execute("select v from meta where k='source_sig'").fetchone()
        if r and r['v'] == sig:
            return None
        try:
            return self.importer(acteur='sync')
        except Exception:   # la vue ne doit jamais tomber pour une source illisible ; l'import manuel montrera l'erreur
            return None

    def importer(self, source_rows=None, acteur='import'):
        depuis_source = source_rows is None
        if source_rows is None:
            if not (self.source and self.source.is_dir()):
                raise CandError('Source documentaire non configurée', 503)
            source_rows, _ = importer_source(self.source)
        with self.lock:
            sauv = self.backup('avant-import')
            cr = maj = inchanges = 0
            with closing(self._db()) as db:
                for s in source_rows:
                    r = db.execute('select * from dossiers where cle=?', (s['cle'],)).fetchone()
                    if r is None:
                        cols = ['cle', 'source', 'statut', 'depose_le', 'relance_prevue_le', 'cree', 'maj'] + list(self.IMPORTES)
                        vals = [s['cle'], 'import', s.get('statut', 'a_etudier'), s.get('depose_le'), s.get('relance_prevue_le'), now(), now()] + [s.get(c) for c in self.IMPORTES]
                        cur = db.execute('insert into dossiers(%s) values(%s)' % (','.join(cols), ','.join('?' * len(cols))), vals)
                        if s.get('statut') in ('depose', 'abandon', 'refus'):
                            self._hist(db, cur.lastrowid, 'statut', 'Importé du suivi : %s. Preuve notée dans le suivi : %s' % (self.LIBELLES.get(s['statut']), s.get('preuve') or '—'), acteur)
                        else:
                            self._hist(db, cur.lastrowid, 'import', 'Dossier importé (%s). Rien n\'est envoyé.' % self.LIBELLES.get(s.get('statut', 'a_etudier')), acteur)
                        cr += 1
                        continue
                    edites = set(json.loads(r['edites']))
                    sets, changed = [], []
                    for c in self.IMPORTES:
                        # notes_import n'appartient qu'à l'import ; les autres champs sont protégés dès que l'humain les a touchés.
                        if c != 'notes_import' and c in edites:
                            continue
                        new = s.get(c)
                        if new is None or new == r[c]:
                            continue
                        sets.append(c); changed.append(c)
                    # État venu du suivi : « Déposé » / « Écarté » seulement, jamais de retour en arrière, jamais sur un état fixé à la main.
                    vals_etat, txt_etat = {}, None
                    if 'statut' not in edites and r['statut'] in ('a_etudier', 'pret', 'brouillon') and s.get('statut') in ('depose', 'abandon', 'refus'):
                        vals_etat['statut'] = s['statut']
                        if s['statut'] == 'depose' and s.get('depose_le') and not r['depose_le']:
                            vals_etat['depose_le'] = s['depose_le']
                        if s['statut'] == 'depose' and s.get('relance_prevue_le') and not r['relance_prevue_le'] and 'relance_prevue_le' not in edites:
                            vals_etat['relance_prevue_le'] = s['relance_prevue_le']
                        if s['statut'] in ('abandon', 'refus') and r['prochaine_date'] and 'prochaine_date' not in edites:
                            vals_etat['prochaine_date'] = None      # dossier clos : plus d'action à venir
                        txt_etat = 'Importé du suivi : %s. Preuve notée dans le suivi : %s' % (self.LIBELLES.get(s['statut']), s.get('preuve') or '—')
                    elif r['statut'] in ('abandon', 'refus') and s.get('statut') in ('abandon', 'refus') and r['prochaine_date'] and 'prochaine_date' not in edites:
                        vals_etat['prochaine_date'] = None
                    elif 'statut' not in edites and r['statut'] == 'a_etudier' and s.get('statut') == 'pret':
                        vals_etat['statut'] = 'pret'              # dossier devenu prêt dans le suivi
                    elif r['statut'] == 'depose' and s.get('statut') == 'depose' and 'statut' not in edites:
                        # déjà déposé : on complète seulement les dates manquantes
                        for c in ('depose_le', 'relance_prevue_le'):
                            if s.get(c) and not r[c] and c not in edites:
                                vals_etat[c] = s[c]
                    if sets or vals_etat:
                        allc = sets + list(vals_etat)
                        db.execute('update dossiers set %s, maj=?, rev=rev+1 where id=?' % ','.join(c + '=?' for c in allc),
                                   [s[c] for c in sets] + list(vals_etat.values()) + [now(), r['id']])
                        if sets:
                            self._hist(db, r['id'], 'import', 'Source mise à jour : %s. Modifications humaines conservées.' % ', '.join(changed), acteur)
                        if txt_etat:
                            self._hist(db, r['id'], 'statut', txt_etat, acteur)
                        maj += 1
                    else:
                        inchanges += 1
                if depuis_source:
                    self._meta_set(db, 'source_sig', self._source_sig() or '')
                db.commit()
        return {'crees': cr, 'mis_a_jour': maj, 'inchanges': inchanges, 'sauvegarde': sauv, 'total_source': len(source_rows)}

    # -- édition
    def _creer_extra(self, db, did, b):
        """Point d'extension : champs propres à un tableau dérivé, écrits dans la même transaction que la création."""

    def creer(self, b):
        ent, poste = clean(b.get('entreprise'), 200), clean(b.get('poste'), 300)
        if not ent or not poste:
            raise CandError('Entreprise et poste requis')
        lien = clean(b.get('lien'), 1000)
        if lien and not re.match(r'^https?://', lien):
            raise CandError('Lien http(s) requis')
        email_c = clean(b.get('contact_email'), 200)
        if email_c and not ADDRESS.match(email_c):
            raise CandError('Adresse e-mail invalide')
        cle = cle_dossier(ent, poste, lien)
        with self.lock, closing(self._db()) as db:
            if db.execute('select 1 from dossiers where cle=?', (cle,)).fetchone():
                raise CandError('Cette candidature existe déjà', 409)
            cur = db.execute('insert into dossiers(cle, source, entreprise, poste, ville, contrat, lien, canal, contact_nom, contact_email, statut, cree, maj) '
                             'values(?,?,?,?,?,?,?,?,?,?,?,?,?)', (cle, 'manuel', ent, poste, clean(b.get('ville'), 200), clean(b.get('contrat'), 100), lien,
                                                                   b.get('canal') if b.get('canal') in CANAUX else ('portail' if lien else 'inconnu'),
                                                                   clean(b.get('contact_nom'), 200), email_c, 'a_etudier', now(), now()))
            self._creer_extra(db, cur.lastrowid, b)
            self._hist(db, cur.lastrowid, 'creation', self.TXT_CREATION)
            db.commit()
        return self.fiche(cur.lastrowid)

    def modifier(self, did, rev, champs):
        if not isinstance(champs, dict) or not champs:
            raise CandError('Aucun champ')
        bad = set(champs) - set(self.EDITABLES)
        if bad:
            raise CandError('Champ non modifiable : %s' % ', '.join(sorted(bad)))
        with self.lock, closing(self._db()) as db:
            r = db.execute('select * from dossiers where id=?', (did,)).fetchone()
            if not r:
                raise CandError(self.NOUN + ' introuvable', 404)
            if rev != r['rev']:
                raise CandError('Cette fiche a changé depuis ton ouverture. Recharge-la pour ne rien perdre.', 409, courant=self.fiche(did))
            vals, edites, notes = {}, set(json.loads(r['edites'])), []
            for k, v in champs.items():
                if k in DATES_TS:
                    v = day_ts(v)
                elif k == 'adequation':
                    v = int(v) if v not in (None, '') else None
                    if v is not None and not 1 <= v <= 5:
                        raise CandError('Adéquation de 1 à 5')
                elif k == 'contact_email':
                    v = clean(v, 200)
                    if v and not ADDRESS.match(v):
                        raise CandError('Adresse e-mail invalide')
                elif k == 'lien':
                    v = clean(v, 1000)
                    if v and not re.match(r'^https?://', v):
                        raise CandError('Lien http(s) requis')
                elif k == 'canal':
                    if v not in CANAUX:
                        raise CandError('Canal inconnu')
                elif k == 'cv_key':
                    v = v or None
                    if v:
                        self.cv_path(v)
                else:
                    v = clean(v, TEXT_MAX if k in ('lettre', 'notes') else 500)
                if v != r[k]:
                    vals[k] = v
                    edites.add(k)
                    notes.append(k)
            if not vals:
                return self.fiche(did)
            db.execute('update dossiers set %s, edites=?, maj=?, rev=rev+1 where id=?' % ','.join(k + '=?' for k in vals),
                       list(vals.values()) + [json.dumps(sorted(edites)), now(), did])
            self._hist(db, did, 'edition', 'Modifié : %s.' % ', '.join(notes))
            db.commit()
        return self.fiche(did)

    def etat(self, did, rev, action, date=None, confirme=False):
        """Changements d'état faisant foi. « envoyé » et « déposé » exigent une confirmation humaine explicite."""
        table = self.ACTIONS
        if action not in table:
            raise CandError('Action inconnue')
        if action in self.CONFIRMEES and confirme is not True:
            raise CandError('Confirmation requise : cela atteste que tu as réellement envoyé / déposé. GONA ne le fait jamais.', 400)
        ts = day_ts(date) if date else now()
        with self.lock, closing(self._db()) as db:
            r = db.execute('select * from dossiers where id=?', (did,)).fetchone()
            if not r:
                raise CandError(self.NOUN + ' introuvable', 404)
            if rev != r['rev']:
                raise CandError('Cette fiche a changé depuis ton ouverture. Recharge-la pour ne rien perdre.', 409, courant=self.fiche(did))
            sets = {'statut': table[action]}
            edites = set(json.loads(r['edites'])) | {'statut'}
            if action == 'envoi_confirme':
                sets.update(envoye_le=ts, relance_prevue_le=r['relance_prevue_le'] or ts + RELANCE_DELAI_JOURS * 86400)
                txt = 'Envoi par mail CONFIRMÉ par Thibaud (%s).' % datetime.fromtimestamp(ts, TZ).strftime('%d/%m/%Y %H:%M')
            elif action == 'depot_confirme':
                sets.update(depose_le=ts, relance_prevue_le=r['relance_prevue_le'] or ts + RELANCE_DELAI_JOURS * 86400)
                txt = 'Dépôt sur le portail CONFIRMÉ par Thibaud (%s).' % datetime.fromtimestamp(ts, TZ).strftime('%d/%m/%Y %H:%M')
            elif action == 'reponse':
                sets.update(reponse_le=ts); txt = 'Réponse reçue (%s).' % datetime.fromtimestamp(ts, TZ).strftime('%d/%m/%Y')
            elif action == 'entretien':
                sets.update(entretien_le=ts); txt = self.TXT_ENTRETIEN % datetime.fromtimestamp(ts, TZ).strftime('%d/%m/%Y %H:%M')
            elif action == 'reouvrir':
                txt = 'Candidature rouverte (non envoyée).'
                sets['statut'] = 'brouillon' if db.execute("select 1 from brouillons where dossier_id=? and etat='ouvert' and box!='local'", (did,)).fetchone() else 'pret'
            else:
                txt = self.TXT_ETAT[action]
            db.execute('update dossiers set %s, edites=?, maj=?, rev=rev+1 where id=?' % ','.join(k + '=?' for k in sets),
                       list(sets.values()) + [json.dumps(sorted(edites)), now(), did])
            self._hist(db, did, 'statut', txt)
            db.commit()
        return self.fiche(did)

    # -- brouillons mail
    def _need_mail(self):
        if self.mail is None:
            raise MailError('Messagerie non branchée sur cette installation', 503)

    def _row_brouillon(self, db, did, genre):
        return db.execute("select * from brouillons where dossier_id=? and genre=? and etat='ouvert' order by id desc", (did, genre)).fetchone()

    def brouillon_vue(self, did, genre='candidature'):
        """Relit le brouillon DANS la boîte (source de vérité) ; jamais une copie de la base."""
        with closing(self._db()) as db:
            d = db.execute('select * from dossiers where id=?', (did,)).fetchone()
            if not d:
                raise CandError(self.NOUN + ' introuvable', 404)
            b = self._row_brouillon(db, did, genre)
        base = {'existe': False, 'peut_creer': bool(d['contact_email']), 'raison': None if d['contact_email'] else
                'Aucune adresse connue : rien n\'est inventé. Ouvre le lien du portail, ou saisis l\'adresse du contact.',
                'genre': genre, 'boite': self.box, 'cv_propose': self.cv_info(d['cv_key']), 'defaut': self._defauts(d, genre)}
        if not b:
            return base
        if b['box'] == 'local':
            return dict(base, existe=True, local=True, objet=b['local_objet'], corps=b['local_corps'], etag='local-%s' % b['maj'], pieces=[], genre=genre)
        self._need_mail()
        raw = self.mail.fetch(b['box'], b['message_id'])
        if raw is None:
            return dict(base, existe=False, introuvable=True,
                        raison='Le brouillon n\'est plus dans la boîte (supprimé ou déplacé depuis ton application mail). Tu peux le recréer.')
        p = parse_message(raw)
        return dict(base, existe=True, dossier_boite=b['folder'], boite=b['box'], pieces_ok=True, **public_view(p))

    def _defauts(self, d, genre):
        if genre == 'relance':
            return self._texte_relance(dict(d))
        sig = self.signature or ''
        corps = (d['lettre'] or '').strip()
        return {'objet': 'Candidature — %s%s' % (d['poste'], ' (réf. %s)' % d['ref'] if d['ref'] else ''), 'corps': corps}

    def _texte_relance(self, d):
        envoi = d.get('envoye_le') or d.get('depose_le')
        quand = datetime.fromtimestamp(envoi, TZ).strftime('%d/%m/%Y') if envoi else None
        via = 'par mail' if d.get('envoye_le') else 'sur votre site carrière'
        salut = 'Bonjour %s,' % d['contact_nom'] if d.get('contact_nom') else 'Bonjour,'
        corps = ('%s\n\nJe me permets de revenir vers vous au sujet de ma candidature au poste de %s%s, transmise %s%s.\n\n'
                 'Elle reste d\'actualité pour moi. Je serais heureux d\'échanger avec vous, et je peux vous apporter tout complément utile.\n\n'
                 'Dans l\'attente de votre retour, je vous souhaite une bonne journée.\n\nCordialement%s') % (
            salut, d['poste'], ' (réf. %s)' % d['ref'] if d.get('ref') else '', via, ' le %s' % quand if quand else '',
            ',\n' + self.signature if self.signature else '')
        return {'objet': 'Relance — candidature %s%s' % (d['poste'], ' (réf. %s)' % d['ref'] if d.get('ref') else ''), 'corps': corps}

    def brouillon_ecrire(self, did, rev, genre, a, objet, corps, cv_key=None, etag=None, cc=None, avec_cv=None):
        """Crée ou enregistre le brouillon dans la VRAIE boîte puis le relit : destinataire, objet, corps et pièce jointe vérifiés."""
        if genre not in ('candidature', 'relance'):
            raise CandError('Genre inconnu')
        a = clean(a, 300)
        if not a or not all(ADDRESS.match(x.strip()) for x in a.split(',')):
            raise CandError('Adresse de destinataire invalide ou absente : rien n\'est inventé.')
        cc = clean(cc, 300)
        if cc and not all(ADDRESS.match(x.strip()) for x in cc.split(',')):
            raise CandError('Adresse en copie invalide')
        objet, corps = clean(objet, 300), (corps or '').replace('\x00', '')[:TEXT_MAX]
        if not objet or not corps.strip():
            raise CandError('Objet et corps requis')
        self._need_mail()
        with self.lock:
            with closing(self._db()) as db:
                d = db.execute('select * from dossiers where id=?', (did,)).fetchone()
                if not d:
                    raise CandError(self.NOUN + ' introuvable', 404)
                if rev is not None and rev != d['rev']:
                    raise CandError('Cette fiche a changé depuis ton ouverture. Recharge-la pour ne rien perdre.', 409, courant=self.fiche(did))
                b = self._row_brouillon(db, did, genre)
            key = cv_key if cv_key is not None else d['cv_key']
            if avec_cv is None:
                avec_cv = genre == 'candidature'
            cv = self._cv_piece(key) if (avec_cv and key) else None
            if genre == 'candidature' and not cv and self.CV_REQUIS:
                raise CandError('Choisis le CV à joindre avant d\'enregistrer le brouillon.')
            autres, old_mid, in_reply = [], None, None
            if b and b['box'] != 'local':
                raw = self.mail.fetch(b['box'], b['message_id'])
                if raw is not None:
                    cur = parse_message(raw)
                    if etag and etag != cur['etag']:
                        raise CandError('Le brouillon a été modifié dans la boîte depuis ton ouverture. Recharge-le.', 409, courant=public_view(cur))
                    autres = [(p['nom'], p['type'], p['_data']) for p in cur['pieces'] if not p['cv']]   # pièces ajoutées ailleurs : conservées
                    old_mid = b['message_id']
            mid, raw_new = build_message(self.mail.from_addr(self.box), a, objet, corps, cv=cv, cc=cc, in_reply_to=in_reply,
                                         others=autres, dossier_id=did, genre=genre)
            folder = self.mail.append(self.box, raw_new, mid)
            # relecture réelle avant d'avouer le succès ; sans elle, l'ancienne version reste intacte
            back = self.mail.fetch(self.box, mid)
            if back is None:
                raise MailError('Le brouillon n\'a pas pu être relu dans la boîte : ancienne version conservée', 502)
            p = parse_message(back)
            ok = (p['objet'] == objet and p['corps'].strip() == corps.strip() and a.replace(' ', '') in p['a'].replace(' ', '').replace('"', ''))
            if cv:
                ok = ok and any(x['cv'] and x['sha256'] == hashlib.sha256(cv[1]).hexdigest() and x['nom'] == cv[0] for x in p['pieces'])
            if not ok:
                raise MailError('Relecture du brouillon différente de ce qui a été enregistré : ancienne version conservée', 502)
            if old_mid:
                self.mail.delete(self.box, old_mid)
            with closing(self._db()) as db:
                if b:
                    db.execute('update brouillons set message_id=?, folder=?, destinataire=?, objet=?, cv_key=?, maj=?, box=? where id=?',
                               (mid, folder, a, objet, key if cv else None, now(), self.box, b['id']))
                else:
                    db.execute('insert into brouillons(dossier_id, genre, box, message_id, folder, destinataire, objet, cv_key, cree, maj) values(?,?,?,?,?,?,?,?,?,?)',
                               (did, genre, self.box, mid, folder, a, objet, key if cv else None, now(), now()))
                sets, args = ['maj=?', 'rev=rev+1'], [now()]
                if genre == 'candidature':
                    newed = set(json.loads(d['edites']))
                    if d['statut'] in ('a_etudier', 'pret'):
                        sets.append("statut='brouillon'")
                    if d['contact_email'] != a and ',' not in a:
                        sets.append('contact_email=?'); args.append(a); newed.add('contact_email')
                    if key != d['cv_key']:
                        sets.append('cv_key=?'); args.append(key); newed.add('cv_key')
                    sets.append('edites=?'); args.append(json.dumps(sorted(newed)))
                db.execute('update dossiers set %s where id=?' % ','.join(sets), args + [did])
                self._hist(db, did, 'brouillon', ('Brouillon %s enregistré dans la boîte « %s » (non envoyé)%s.' % (
                    'de relance' if genre == 'relance' else 'de candidature', self.box, ' · CV : %s' % cv[0] if cv else '')))
                db.commit()
        return {'enregistre': True, 'vue': self.brouillon_vue(did, genre), 'fiche': self.fiche(did)}

    def brouillon_piece(self, did, n, genre='candidature'):
        with closing(self._db()) as db:
            b = self._row_brouillon(db, did, genre)
        if not b or b['box'] == 'local':
            raise CandError('Aucun brouillon', 404)
        self._need_mail()
        raw = self.mail.fetch(b['box'], b['message_id'])
        if raw is None:
            raise CandError('Brouillon introuvable dans la boîte', 404)
        pieces = parse_message(raw)['pieces']
        if not 0 <= n < len(pieces):
            raise CandError('Pièce inconnue', 404)
        p = pieces[n]
        return p['nom'], p['type'], p['_data']

    def cv_apercu(self, key):
        p = self.cv_path(key)
        return p.name, p.read_bytes()

    def brouillon_detacher(self, did, genre):
        """Ferme le suivi du brouillon SANS le supprimer de la boîte (suppression irréversible : jamais d'ici)."""
        with self.lock, closing(self._db()) as db:
            db.execute("update brouillons set etat='clos', maj=? where dossier_id=? and genre=? and etat='ouvert'", (now(), did, genre))
            self._hist(db, did, 'brouillon', 'Brouillon détaché du suivi (il reste dans la boîte, rien n\'est supprimé).')
            db.commit()
        return self.fiche(did)

    # -- relance
    def _peut_relancer(self, d):
        if d['statut'] in self.FINAUX:
            return False, self.NOUN + ' close : pas de relance.'
        if d['reponse_le'] or d['statut'] in self.REPONDUS:
            return False, 'Une réponse est déjà arrivée : pas de relance.'
        if not (d['envoye_le'] or d['depose_le']) or d['statut'] not in ('envoye', 'depose'):
            return False, 'Pas encore envoyée ni déposée (confirmé) : il n\'y a rien à relancer.'
        return True, None

    def relancer(self, did):
        """Un clic : prépare un brouillon de relance contextualisé. Jamais d'envoi. Sans doublon : un brouillon ouvert est réutilisé."""
        with self.lock:
            d = self.fiche(did)
            ok, raison = self._peut_relancer(d)
            if not ok:
                raise CandError(raison, 409)
            with closing(self._db()) as db:
                ouvert = self._row_brouillon(db, did, 'relance')
            if ouvert:
                vue = self.brouillon_vue(did, 'relance')
                if vue.get('existe'):
                    return {'deja': True, 'vue': vue, 'fiche': self.fiche(did)}
                with closing(self._db()) as db:   # brouillon disparu de la boîte : on referme l'ancien suivi, puis on recrée
                    db.execute("update brouillons set etat='clos', maj=? where id=?", (now(), ouvert['id']))
                    self._hist(db, did, 'brouillon', 'Ancien brouillon de relance introuvable dans la boîte : suivi refermé.')
                    db.commit()
            txt = self._texte_relance(d)
            if d['contact_email'] and self.mail is not None:
                res = self.brouillon_ecrire(did, None, 'relance', d['contact_email'], txt['objet'], txt['corps'], avec_cv=False)
                return {'deja': False, 'vue': res['vue'], 'fiche': res['fiche']}
            with closing(self._db()) as db:
                db.execute("insert into brouillons(dossier_id, genre, box, local_objet, local_corps, cree, maj) values(?,?,?,?,?,?,?)",
                           (did, 'relance', 'local', txt['objet'], txt['corps'], now(), now()))
                db.execute('update dossiers set maj=?, rev=rev+1 where id=?', (now(), did))
                self._hist(db, did, 'brouillon', 'Texte de relance préparé en local (aucune adresse connue : rien n\'est inventé, rien n\'est envoyé).')
                db.commit()
            return {'deja': False, 'vue': self.brouillon_vue(did, 'relance'), 'fiche': self.fiche(did)}

    def relance_locale_ecrire(self, did, objet, corps):
        with self.lock, closing(self._db()) as db:
            b = self._row_brouillon(db, did, 'relance')
            if not b or b['box'] != 'local':
                raise CandError('Aucun texte local de relance', 404)
            db.execute('update brouillons set local_objet=?, local_corps=?, maj=? where id=?', (clean(objet, 300), (corps or '')[:TEXT_MAX], now(), b['id']))
            self._hist(db, did, 'brouillon', 'Texte de relance local modifié.')
            db.commit()
        return self.brouillon_vue(did, 'relance')

    def relance_faite(self, did, rev, date=None, confirme=False):
        if confirme is not True:
            raise CandError('Confirmation requise : cela atteste que tu as réellement envoyé la relance.', 400)
        ts = day_ts(date) if date else now()
        with self.lock, closing(self._db()) as db:
            r = db.execute('select * from dossiers where id=?', (did,)).fetchone()
            if not r:
                raise CandError(self.NOUN + ' introuvable', 404)
            if rev != r['rev']:
                raise CandError('Cette fiche a changé depuis ton ouverture. Recharge-la pour ne rien perdre.', 409, courant=self.fiche(did))
            db.execute("update brouillons set etat='clos', maj=? where dossier_id=? and genre='relance' and etat='ouvert'", (now(), did))
            db.execute('update dossiers set derniere_relance_le=?, relance_prevue_le=?, maj=?, rev=rev+1 where id=?',
                       (ts, ts + RELANCE_DELAI_JOURS * 86400, now(), did))
            self._hist(db, did, 'relance', 'Relance ENVOYÉE (confirmée par Thibaud) le %s. Prochaine relance possible dans %d jours.' % (
                datetime.fromtimestamp(ts, TZ).strftime('%d/%m/%Y'), RELANCE_DELAI_JOURS))
            db.commit()
        return self.fiche(did)

    # -- dossier local
    def dossier_chemin(self, did):
        with closing(self._db()) as db:
            r = db.execute('select dossier_rel from dossiers where id=?', (did,)).fetchone()
        if not r or not r['dossier_rel'] or not self.source:
            raise CandError('Aucun dossier local pour cette candidature', 404)
        p = (self.source / r['dossier_rel']).resolve()
        if self.source.resolve() not in p.parents or p.suffix != '.md' or not p.is_file():
            raise CandError('Dossier local introuvable', 404)
        return p

    def ouvrir_dossier(self, did):
        p = self.dossier_chemin(did)
        if self.opener is None:
            raise CandError('Ouverture locale non activée sur cette installation', 503)
        self.opener(p)
        with closing(self._db()) as db:
            self._hist(db, did, 'dossier', 'Dossier local ouvert sur le poste.')
            db.commit()
        return {'ouvert': True, 'nom': p.name}

    def exporter(self):
        with closing(self._db()) as db:
            return {'exporte_le': now(), 'dossiers': [dict(r) for r in db.execute('select * from dossiers')],
                    'historique': [dict(r) for r in db.execute('select * from historique')],
                    'brouillons': [dict(r) for r in db.execute('select * from brouillons')]}


def xdg_opener(path):
    """Ouvre un fichier dans l'application du poste (session graphique de l'utilisateur)."""
    env = dict(os.environ)
    env.setdefault('DISPLAY', ':0')
    env.setdefault('XDG_RUNTIME_DIR', '/run/user/%d' % os.getuid())
    subprocess.Popen(['xdg-open', str(path)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
