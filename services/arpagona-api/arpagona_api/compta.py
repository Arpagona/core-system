"""Onglet Compta : devis, factures, avoirs, encaissements — émetteurs cloisonnés (configurés par installation).

Cadre légal : reports/2026-12-03-compta-cadre-legal.md (service-public.fr F31808, F23208, F23211, F10029,
F36018, F21746 ; economie.gouv.fr « Devis obligatoire » ; impots.gouv.fr facturation électronique).

Principes appliqués par le code (pas par la bonne volonté) :
- Une base SQLite par entité : aucune requête ne traverse les entités.
- Numéro attribué à l'ÉMISSION, dans une transaction unique, séquence continue par série et par année.
- Facture ou avoir émis = verrouillé : des déclencheurs SQL refusent UPDATE et DELETE. Correction = avoir.
- Encaissements et journal d'événements en ajout seul. Annuler un encaissement = écriture inverse.
- Empreinte SHA-256 par document émis ; `controle()` relit toute la chaîne (trous, doublons, empreintes).
- L'agent (jeton de service) prépare des brouillons ; émettre, marquer envoyé, accepter/refuser, encaisser,
  avoir, profil d'émetteur : humain seulement. Le module n'envoie JAMAIS rien à un client.
- Données de démo : drapeau demo=1, émetteur fictif, série propre `DEMO-…`, retirables.
- Sauvegarde : export JSON + PDF des pièces émises dans un dépôt git local (`<racine>/.git`), jamais poussé.
Bibliothèque standard seulement.
"""
import contextlib
import csv
import difflib
import hashlib
import io
import json
import os
import re
import sqlite3
import subprocess
import threading
import unicodedata
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

from . import compta_pdf

TZ = ZoneInfo('Europe/Paris')
# Émetteurs de CETTE installation. Vides par défaut : le code est commun, les émetteurs sont une configuration
# propre à chaque installation (fichier ARPAGONA_COMPTA_ENTITIES_FILE). Aucun nom d'entreprise n'est écrit dans le code.
ENTITES = {}        # id -> nom affiché
CODES = {}          # id -> code de série (ex. FA-ABC-2026-0001)
LOGOS = {}          # id -> logo par défaut de l'émetteur (fichier dans assets/)
ENTITE_RE = re.compile(r'^[a-z0-9][a-z0-9_-]{0,31}$')


def configure_entites(spec):
    """Remplace les émetteurs de l'installation. `spec` : {id: {"nom": ..., "code": ..., "logo": ...}}.
    Entrée douteuse = ignorée. Modifie les dictionnaires en place (les importeurs gardent la même référence)."""
    ent, cod, log = {}, {}, {}
    for eid, v in (spec or {}).items():
        if not isinstance(v, dict) or not ENTITE_RE.fullmatch(str(eid)):
            continue
        nom = str(v.get('nom') or '').strip()[:80]
        if not nom:
            continue
        ent[eid] = nom
        cod[eid] = re.sub(r'[^A-Z0-9]', '', str(v.get('code') or eid).upper())[:6] or eid.upper()[:3]
        if v.get('logo') and re.fullmatch(r'[A-Za-z0-9_.-]{1,64}\.png', str(v['logo'])):
            log[eid] = str(v['logo'])
    for d, n in ((ENTITES, ent), (CODES, cod), (LOGOS, log)):
        d.clear(); d.update(n)
    return dict(ENTITES)


def charger_entites(path):
    """Lit le fichier d'émetteurs de l'installation. Absent, illisible ou vide : aucun émetteur (Compta vide)."""
    try:
        return configure_entites(json.loads(Path(path).read_text(encoding='utf-8'))) if path else configure_entites({})
    except (OSError, ValueError):
        return configure_entites({})
SCHEMA_VERSION = 1
MODES = ('virement', 'cheque', 'cb', 'especes', 'prelevement', 'autre')
TVA_TAUX = ('0', '2.1', '5.5', '10', '20')
KINDS_LIGNE = ('service', 'bien')
HUMAN_ONLY = {'devis_statut', 'emettre', 'envoye', 'paiement', 'paiement_annuler', 'avoir', 'profil',
              'profil_confirmer', 'facture_supprimer', 'devis_valider'}
URGENCES = {'rouge': 'Urgent', 'orange': 'À surveiller', 'vert': 'À jour'}
RANG = {'vert': 0, 'orange': 1, 'rouge': 2}
DELAI_FACTURE_J = 30
RELANCE_ORANGE_J, RELANCE_ROUGE_J = 1, 15      # jours de retard : orange dès 1, rouge dès 15
DEVIS_ORANGE_J, DEVIS_ROUGE_J = 14, 30         # jours sans réponse après envoi
ECHEANCE_PROCHE_J = 7

DEMO_EMETTEUR = {
    'delai_jours': DELAI_FACTURE_J, 'validite_devis_jours': 30, 'escompte': 'Escompte pour paiement anticipé : néant',
    'penalites': "Taux d'intérêt appliqué par la BCE à son opération de refinancement la plus récente, majoré de 10 points de pourcentage", 'code': 'DEMO',
    'forme': 'societe', 'nom': '[DEMO] Société Démonstration', 'nom_commercial': '[DEMO]', 'forme_societe': 'SAS',
    'capital': '1 000 €', 'siren': '000000000', 'adresse': '1 rue de la Démo', 'cp': '00000', 'ville': 'Démoville',
    'tva_regime': 'assujetti', 'tva_intra': 'FR00000000000', 'rcs': 'RCS [DEMO]', 'email': 'demo@example.invalid',
    'tel': '', 'iban': '', 'mediateur': '', 'option_debits': False, 'confirme': True,
    'micro': True, 'activite': 'services', 'debut_activite': '',
}
PROFIL_DEFAUT = {
    'forme': 'ei', 'nom': '', 'nom_commercial': '', 'forme_societe': '', 'capital': '', 'siren': '', 'adresse': '',
    'cp': '', 'ville': '', 'tva_regime': 'franchise', 'tva_intra': '', 'rcs': '', 'email': '', 'tel': '', 'iban': '',
    'mediateur': '', 'option_debits': False, 'delai_jours': DELAI_FACTURE_J,
    'micro': False, 'activite': 'services', 'debut_activite': '', 'logo': '',
    'penalites': "Taux d'intérêt appliqué par la BCE à son opération de refinancement la plus récente, majoré de 10 points de pourcentage",
    'escompte': 'Escompte pour paiement anticipé : néant', 'validite_devis_jours': 30, 'code': '', 'confirme': False,
}
CHAMPS_PROFIL = set(PROFIL_DEFAUT)

# Seuils 2026 (en centimes). Sources : impots.gouv.fr « En tant que micro-entrepreneur, puis-je être redevable de la TVA ? »
# (modifié le 18/11/2026) ; « Pour rester micro-entrepreneur… » (modifié le 14/10/2026) ; service-public F21746 (vérifié 01/01/2026).
SEUILS_FRANCHISE = {'services': (3750000, 4125000), 'vente': (8500000, 9350000)}   # base N-1 / majoré N
SEUILS_MICRO = {'services': 8360000, 'vente': 20310000}                             # 2026-2028
SEUIL_ORANGE = 0.8


class ComptaError(Exception):
    def __init__(self, message, status=400, extra=None):
        super().__init__(message)
        self.status = status
        self.extra = extra or {}


def D(x, default='0'):
    try:
        return Decimal(str(x if x not in (None, '') else default).replace(',', '.').replace(' ', ''))
    except InvalidOperation:
        raise ComptaError('Nombre invalide : %r' % (x,))


def cents(d):
    return int((d * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def eur(c):
    s = '{:,.2f}'.format(abs(c) / 100).replace(',', ' ').replace('.', ',')
    return ('-' if c < 0 else '') + s + ' €'


def now():
    return datetime.now(TZ)


def txt(v, n=300):
    return re.sub(r'[\x00-\x08\x0b-\x1f]', '', str(v or '')).strip()[:n]


_STOP = {'chez', 'le', 'la', 'les', 'de', 'du', 'des', 'sarl', 'sas', 'eurl', 'sasu', 'ei', 'monsieur', 'madame', 'm', 'mme', 'mr', 'societe', 'ets'}


def _norm(s):
    """Nom comparable : sans accents, sans casse, sans étiquette [DEMO]."""
    s = re.sub(r'\[[^\]]*\]', ' ', str(s or ''))
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
    return ' '.join(re.findall(r'[a-z0-9]+', s))


# ------------------------------------------------------------------ calcul

def normaliser_lignes(lines, regime):
    out = []
    for i, l in enumerate(lines or []):
        if not isinstance(l, dict):
            raise ComptaError('Ligne %d invalide' % (i + 1))
        tva = '0' if regime == 'franchise' else format(D(l.get('tva'), '20').normalize(), 'f')
        if D(tva) not in [D(t) for t in TVA_TAUX]:
            raise ComptaError('Taux de TVA non reconnu : %s' % tva)
        kind = l.get('kind') if l.get('kind') in KINDS_LIGNE else 'service'
        out.append({'desc': txt(l.get('desc'), 400), 'qty': str(D(l.get('qty'), '1')), 'unit': txt(l.get('unit'), 12) or 'u',
                    'pu_ht': str(D(l.get('pu_ht'), '0')), 'tva': tva, 'remise': str(D(l.get('remise'), '0')), 'kind': kind})
    return out


def calculer(lines):
    """Totaux en centimes. TVA calculée par taux sur la somme des bases (règle usuelle), arrondi commercial."""
    bases, lignes = {}, []
    for l in lines:
        ht = D(l['qty']) * D(l['pu_ht']) * (1 - D(l['remise']) / 100)
        c = cents(ht)
        lignes.append(c)
        bases[l['tva']] = bases.get(l['tva'], 0) + c
    tva_par_taux = {t: cents(Decimal(b) / 100 * D(t) / 100) for t, b in bases.items()}
    ht, tva = sum(bases.values()), sum(tva_par_taux.values())
    return {'lignes_c': lignes, 'ht_c': ht, 'tva_c': tva, 'ttc_c': ht + tva,
            'tva_detail': [{'taux': t, 'base_c': bases[t], 'tva_c': tva_par_taux[t]} for t in sorted(bases, key=D)]}


def nature_operation(lines):
    k = {l.get('kind', 'service') for l in lines}
    return 'Livraison de biens et prestation de services' if k == {'bien', 'service'} else \
        ('Livraison de biens' if k == {'bien'} else 'Prestation de services')


def profil_manquants(p, doc_type='facture'):
    m = []
    if not txt(p.get('nom')): m.append('nom ou dénomination')
    for k, lab in (('siren', 'SIREN'), ('adresse', 'adresse'), ('cp', 'code postal'), ('ville', 'ville')):
        if not txt(p.get(k)): m.append(lab)
    if p.get('siren') and not re.fullmatch(r'\d{9}', re.sub(r'\s', '', p['siren'])): m.append('SIREN à 9 chiffres')
    if p.get('forme') == 'societe':
        if not txt(p.get('forme_societe')): m.append('forme juridique (SAS, SARL…)')
        if not txt(p.get('capital')): m.append('capital social')
    if p.get('tva_regime') == 'assujetti' and not txt(p.get('tva_intra')): m.append('n° de TVA intracommunautaire')
    if not txt(p.get('code')): m.append('code de série')
    if not p.get('confirme'): m.append('confirmation du titulaire')
    return m


# ------------------------------------------------------------------ base

SQL = """
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS clients(id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('pro','particulier')),
  siren TEXT, tva_intra TEXT, address TEXT, cp TEXT, ville TEXT, email TEXT, demo INTEGER NOT NULL DEFAULT 0,
  archived INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS docs(id INTEGER PRIMARY KEY, type TEXT NOT NULL CHECK(type IN ('devis','facture','avoir')),
  demo INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL, number TEXT, client_id INTEGER REFERENCES clients(id),
  client_snap TEXT, issuer_snap TEXT, issue_date TEXT, service_date TEXT, due_date TEXT, valid_until TEXT,
  nature TEXT, lines TEXT NOT NULL DEFAULT '[]', tva_regime TEXT, ht_c INTEGER NOT NULL DEFAULT 0, tva_c INTEGER NOT NULL DEFAULT 0,
  ttc_c INTEGER NOT NULL DEFAULT 0, tva_detail TEXT, notes TEXT, po_number TEXT, delivery_address TEXT, delay_text TEXT,
  ref_id INTEGER, ref_number TEXT, reason TEXT, locked INTEGER NOT NULL DEFAULT 0, sha TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, issued_at TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS docs_number ON docs(number) WHERE number IS NOT NULL;
CREATE TABLE IF NOT EXISTS payments(id INTEGER PRIMARY KEY, doc_id INTEGER NOT NULL REFERENCES docs(id), date TEXT NOT NULL,
  amount_c INTEGER NOT NULL, mode TEXT NOT NULL, ref TEXT, note TEXT, demo INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS seq(serie TEXT NOT NULL, year INTEGER NOT NULL, last INTEGER NOT NULL, PRIMARY KEY(serie, year));
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, ts TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
  doc_id INTEGER, detail TEXT);
CREATE TRIGGER IF NOT EXISTS docs_no_update_locked BEFORE UPDATE ON docs WHEN OLD.locked = 1
  BEGIN SELECT RAISE(ABORT, 'Document émis : modification interdite (créer un avoir)'); END;
CREATE TRIGGER IF NOT EXISTS docs_no_delete_locked BEFORE DELETE ON docs WHEN OLD.locked = 1 AND OLD.demo = 0
  BEGIN SELECT RAISE(ABORT, 'Document émis : suppression interdite (créer un avoir)'); END;
CREATE TRIGGER IF NOT EXISTS docs_no_delete_numbered BEFORE DELETE ON docs WHEN OLD.number IS NOT NULL AND OLD.demo = 0
  BEGIN SELECT RAISE(ABORT, 'Document numéroté : suppression interdite'); END;
CREATE TRIGGER IF NOT EXISTS pay_no_update BEFORE UPDATE ON payments
  BEGIN SELECT RAISE(ABORT, 'Encaissement : ajout seul (écriture inverse pour corriger)'); END;
CREATE TRIGGER IF NOT EXISTS pay_no_delete BEFORE DELETE ON payments WHEN OLD.demo = 0
  BEGIN SELECT RAISE(ABORT, 'Encaissement : ajout seul (écriture inverse pour corriger)'); END;
CREATE TRIGGER IF NOT EXISTS ev_no_update BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT, 'Journal en ajout seul'); END;
CREATE TRIGGER IF NOT EXISTS ev_no_delete BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT, 'Journal en ajout seul'); END;
CREATE TRIGGER IF NOT EXISTS seq_no_delete BEFORE DELETE ON seq BEGIN SELECT RAISE(ABORT, 'Séquence : suppression interdite'); END;
"""


class Compta:
    def __init__(self, root, today=None, git=False):
        self.root = Path(root)
        self._today = today
        self.git = git
        self.lock = threading.RLock()
        self.enabled = True

    # -------------------------------------------------------- infra
    def today(self):
        return self._today() if callable(self._today) else (self._today or now().date())

    def _ent(self, entity):
        if entity not in ENTITES:
            raise ComptaError('Entité inconnue', 404)
        return entity

    def _db(self, entity):
        self._ent(entity)
        d = self.root / entity
        d.mkdir(parents=True, exist_ok=True)
        os.chmod(self.root, 0o700)
        c = sqlite3.connect(str(d / 'compta.db'), timeout=20, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA journal_mode=WAL'); c.execute('PRAGMA foreign_keys=ON')
        c.executescript(SQL)
        cols = {r[1] for r in c.execute('PRAGMA table_info(docs)')}
        for col in ('prep', 'prep_info'):          # devis préparé à la voix : NULL | a_valider | valide (migration douce)
            if col not in cols:
                try:
                    c.execute('ALTER TABLE docs ADD COLUMN %s TEXT' % col)
                except sqlite3.OperationalError:
                    pass
        if not c.execute("SELECT 1 FROM meta WHERE k='emetteur'").fetchone():
            p = dict(PROFIL_DEFAUT, code=CODES[entity], nom_commercial=ENTITES[entity])
            c.execute("INSERT INTO meta VALUES('emetteur',?)", (json.dumps(p),))
            c.execute("INSERT OR IGNORE INTO meta VALUES('schema',?)", (str(SCHEMA_VERSION),))
        return c

    _ts_override = None   # démo seulement : horodatage antidaté pour montrer un devis resté sans réponse

    def _log(self, c, actor, action, doc_id=None, detail=None):
        ts = self._ts_override or now()
        c.execute('INSERT INTO events(ts,actor,action,doc_id,detail) VALUES(?,?,?,?,?)',
                  (ts.isoformat(timespec='seconds'), actor, action, doc_id, json.dumps(detail or {}, ensure_ascii=False)))

    @contextlib.contextmanager
    def _tx(self, c):
        c.execute('BEGIN IMMEDIATE')
        try:
            yield
            c.execute('COMMIT')
        except BaseException:
            c.execute('ROLLBACK')
            raise

    def _guard(self, op, actor):
        if actor == 'agent' and op in HUMAN_ONLY:
            raise ComptaError("Action réservée au titulaire du compte (validation humaine) : %s" % op, 403)

    # -------------------------------------------------------- profil
    def profil(self, entity, demo=False):
        if demo:
            return dict(DEMO_EMETTEUR, code='DEMO')
        with self.lock:
            c = self._db(entity)
            try:
                return self._avec_logo(entity, dict(PROFIL_DEFAUT, **json.loads(c.execute("SELECT v FROM meta WHERE k='emetteur'").fetchone()[0])))
            finally:
                c.close()

    @staticmethod
    def _avec_logo(entity, prof):
        """Réglage `logo` de l'émetteur ; à défaut, logo propre à l'entité. Présentation seulement : hors de l'empreinte du document."""
        prof = dict(prof)
        prof['logo'] = prof.get('logo') or LOGOS.get(entity, '')
        return prof

    def set_profil(self, entity, data, actor='human'):
        self._guard('profil', actor)
        with self.lock:
            c = self._db(entity)
            try:
                p = self.profil(entity)
                new = {k: v for k, v in (data or {}).items() if k in CHAMPS_PROFIL and k != 'confirme'}
                if p['code'] != new.get('code', p['code']) and c.execute("SELECT 1 FROM docs WHERE number IS NOT NULL AND demo=0 LIMIT 1").fetchone():
                    raise ComptaError("Le code de série ne change plus après la première émission")
                for k, v in new.items():
                    p[k] = bool(v) if k in ('option_debits', 'micro') else (int(v) if k in ('delai_jours', 'validite_devis_jours') else txt(v, 400))
                if p['forme'] not in ('ei', 'societe') or p['tva_regime'] not in ('franchise', 'assujetti'):
                    raise ComptaError('Forme ou régime de TVA invalide')
                if p['activite'] not in ('services', 'vente', 'mixte'):
                    raise ComptaError('Activité : services, vente ou mixte')
                if p['debut_activite'] and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', p['debut_activite']):
                    raise ComptaError("Début d'activité : AAAA-MM-JJ")
                p['code'] = re.sub(r'[^A-Z0-9]', '', p['code'].upper())[:6]
                p['confirme'] = False          # toute modification demande une nouvelle confirmation
                c.execute("UPDATE meta SET v=? WHERE k='emetteur'", (json.dumps(p),))
                self._log(c, actor, 'profil', None, {'champs': sorted(new)})
                self._snapshot(entity, c, 'profil')
                return self.profil_etat(entity)
            finally:
                c.close()

    def confirmer_profil(self, entity, actor='human'):
        self._guard('profil_confirmer', actor)
        with self.lock:
            c = self._db(entity)
            try:
                p = self.profil(entity)
                p['confirme'] = True
                manq = [m for m in profil_manquants(p) if m != 'confirmation du titulaire']
                if manq:
                    raise ComptaError('Profil incomplet : ' + ', '.join(manq), 422, {'manquants': manq})
                c.execute("UPDATE meta SET v=? WHERE k='emetteur'", (json.dumps(p),))
                self._log(c, actor, 'profil_confirme')
                self._snapshot(entity, c, 'profil confirmé')
                return self.profil_etat(entity)
            finally:
                c.close()

    def profil_etat(self, entity):
        p = self.profil(entity)
        m = profil_manquants(p)
        return {'profil': p, 'manquants': m, 'pret': not m}

    # -------------------------------------------------------- clients
    def save_client(self, entity, data, actor='agent', demo=False):
        data = data or {}
        kind = data.get('kind') if data.get('kind') in ('pro', 'particulier') else 'pro'
        name = txt(data.get('name'), 160)
        if not name:
            raise ComptaError('Nom du client obligatoire')
        siren = re.sub(r'\s', '', txt(data.get('siren'), 20))
        if siren and not re.fullmatch(r'\d{9}(\d{5})?', siren):
            raise ComptaError('SIREN : 9 chiffres (ou SIRET 14)')
        vals = (name, kind, siren, txt(data.get('tva_intra'), 20), txt(data.get('address'), 200), txt(data.get('cp'), 10),
                txt(data.get('ville'), 80), txt(data.get('email'), 120))
        with self.lock:
            c = self._db(entity)
            try:
                if data.get('id'):
                    cur = c.execute('UPDATE clients SET name=?,kind=?,siren=?,tva_intra=?,address=?,cp=?,ville=?,email=? WHERE id=?',
                                    vals + (int(data['id']),))
                    if not cur.rowcount:
                        raise ComptaError('Client introuvable', 404)
                    cid = int(data['id'])
                else:
                    cid = c.execute('INSERT INTO clients(name,kind,siren,tva_intra,address,cp,ville,email,demo,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)',
                                    vals + (1 if demo else 0, now().isoformat(timespec='seconds'))).lastrowid
                self._log(c, actor, 'client', None, {'id': cid, 'name': name})
                self._snapshot(entity, c, 'client')
                return self._client(c, cid)
            finally:
                c.close()

    def _client(self, c, cid):
        r = c.execute('SELECT * FROM clients WHERE id=?', (cid,)).fetchone()
        if not r:
            raise ComptaError('Client introuvable', 404)
        return dict(r)

    # -------------------------------------------------------- documents
    def _doc(self, c, did, entity=None):
        r = c.execute('SELECT * FROM docs WHERE id=?', (int(did),)).fetchone()
        if not r:
            raise ComptaError('Document introuvable', 404)
        return self._decode(c, r)

    def _decode(self, c, r):
        d = dict(r)
        d['lines'] = json.loads(d['lines'] or '[]')
        for k in ('client_snap', 'issuer_snap', 'tva_detail'):
            d[k] = json.loads(d[k]) if d[k] else None
        if d['client_id'] and not d['client_snap']:
            cl = c.execute('SELECT * FROM clients WHERE id=?', (d['client_id'],)).fetchone()
            d['client'] = dict(cl) if cl else None
        else:
            d['client'] = d['client_snap']
        return d

    def save_doc(self, entity, data, actor='agent', demo=False):
        """Crée ou met à jour un BROUILLON (devis ou facture)."""
        data = data or {}
        typ = data.get('type')
        if typ not in ('devis', 'facture'):
            raise ComptaError('Type : devis ou facture')
        with self.lock:
            c = self._db(entity)
            try:
                prof = self.profil(entity, demo)
                regime = prof['tva_regime']
                lines = normaliser_lignes(data.get('lines'), regime)
                tot = calculer(lines)
                if data.get('client_id'):
                    self._client(c, int(data['client_id']))
                fields = dict(client_id=int(data['client_id']) if data.get('client_id') else None,
                              service_date=txt(data.get('service_date'), 10) or None, due_date=txt(data.get('due_date'), 10) or None,
                              valid_until=txt(data.get('valid_until'), 10) or None, notes=txt(data.get('notes'), 1500),
                              po_number=txt(data.get('po_number'), 60), delivery_address=txt(data.get('delivery_address'), 200),
                              delay_text=txt(data.get('delay_text'), 200), nature=nature_operation(lines) if lines else None,
                              lines=json.dumps(lines, ensure_ascii=False), tva_regime=regime, ht_c=tot['ht_c'], tva_c=tot['tva_c'],
                              ttc_c=tot['ttc_c'], tva_detail=json.dumps(tot['tva_detail']))
                for k in ('service_date', 'due_date', 'valid_until'):
                    if fields[k] and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', fields[k]):
                        raise ComptaError('Date invalide (AAAA-MM-JJ) : %s' % k)
                ts = now().isoformat(timespec='seconds')
                if data.get('id'):
                    cur = self._doc(c, data['id'])
                    if cur['locked'] or cur['status'] not in ('brouillon',):
                        raise ComptaError('Seul un brouillon se modifie' + (' (document émis : créer un avoir)' if cur['locked'] else ''), 409)
                    if cur['type'] != typ:
                        raise ComptaError('Le type ne change pas')
                    sets = ','.join('%s=?' % k for k in fields) + ',updated_at=?'
                    c.execute('UPDATE docs SET ' + sets + ' WHERE id=?', list(fields.values()) + [ts, cur['id']])
                    did = cur['id']
                    if cur.get('prep') == 'valide':      # toute modification annule la validation
                        c.execute("UPDATE docs SET prep='a_valider' WHERE id=?", (did,))
                        self._log(c, actor, 'devis_validation_annulee', did, {'motif': 'modifié'})
                else:
                    if typ == 'devis' and not fields['valid_until']:
                        fields['valid_until'] = (self.today() + timedelta(days=int(prof.get('validite_devis_jours') or 30))).isoformat()
                    cols = ['type', 'demo', 'status', 'created_at', 'updated_at'] + list(fields)
                    did = c.execute('INSERT INTO docs(%s) VALUES(%s)' % (','.join(cols), ','.join('?' * len(cols))),
                                    [typ, 1 if demo else 0, 'brouillon', ts, ts] + list(fields.values())).lastrowid
                self._log(c, actor, 'brouillon', did, {'type': typ, 'ttc_c': tot['ttc_c']})
                self._snapshot(entity, c, 'brouillon %s #%d' % (typ, did))
                return self._doc(c, did)
            finally:
                c.close()

    def supprimer_brouillon(self, entity, did, actor='agent'):
        with self.lock:
            c = self._db(entity)
            try:
                d = self._doc(c, did)
                if d['locked'] or d['number'] or d['status'] != 'brouillon':
                    raise ComptaError('Seul un brouillon non numéroté se supprime', 409)
                self._log(c, actor, 'brouillon_supprime', d['id'], {'copie': {k: d[k] for k in ('type', 'lines', 'client_id', 'notes', 'ttc_c')}})
                c.execute('DELETE FROM docs WHERE id=?', (d['id'],))
                self._snapshot(entity, c, 'brouillon supprimé #%d' % d['id'])
                return {'ok': True}
            finally:
                c.close()

    def devis_statut(self, entity, did, statut, actor='human'):
        """brouillon → envoye (validation de l'envoi par le titulaire) → accepte | refuse."""
        self._guard('devis_statut', actor)
        ordre = {'envoye': ('brouillon',), 'accepte': ('envoye',), 'refuse': ('envoye',)}
        if statut not in ordre:
            raise ComptaError('Statut invalide')
        with self.lock:
            c = self._db(entity)
            try:
                d = self._doc(c, did)
                if d['type'] != 'devis' or d['status'] not in ordre[statut]:
                    raise ComptaError('Transition impossible : %s → %s' % (d['status'], statut), 409)
                if statut == 'envoye':
                    if d.get('prep') == 'a_valider':
                        raise ComptaError('Devis préparé par l\'agent : valide-le d\'abord (bouton « Valider »)', 409)
                    manq = self._manques_devis(c, d, self.profil(entity, bool(d['demo'])))
                    if manq:
                        raise ComptaError('Devis incomplet : ' + ', '.join(manq), 422, {'manquants': manq})
                    with self._tx(c):
                        num = self._attribuer(c, entity, d, 'DE')
                        c.execute('UPDATE docs SET status=?, number=?, issue_date=?, updated_at=? WHERE id=?',
                                  ('envoye', num, self.today().isoformat(), now().isoformat(timespec='seconds'), d['id']))
                        self._log(c, actor, 'devis_' + statut, d['id'])
                else:
                    c.execute('UPDATE docs SET status=?, updated_at=? WHERE id=?', (statut, now().isoformat(timespec='seconds'), d['id']))
                    self._log(c, actor, 'devis_' + statut, d['id'])
                self._snapshot(entity, c, 'devis %s #%d' % (statut, d['id']))
                return self._doc(c, d['id'])
            finally:
                c.close()

    # -------------------------------------------------------- devis par commande vocale
    # L'agent comprend la phrase ; ce module fait le travail déterministe : retrouver le client, poser un brouillon,
    # appliquer une correction, journaliser. Rien ne part vers un tiers ; la validation est humaine (HUMAN_ONLY).
    def chercher_clients(self, entity, requete, demo=False):
        """Clients dont le nom correspond à la requête. Liste vide = absent ; plusieurs = homonymes. Jamais de croisement d'entités."""
        nq = _norm(requete)
        toks = [t for t in nq.split() if t not in _STOP] or nq.split()
        if not toks:
            return {'niveau': 'aucun', 'clients': []}
        exact, tous, proches = [], [], []
        with self.lock:
            c = self._db(entity)
            try:
                rows = [dict(r) for r in c.execute('SELECT * FROM clients WHERE demo=? AND archived=0 ORDER BY name', (1 if demo else 0,))]
            finally:
                c.close()
        for cl in rows:
            nn = _norm(cl['name'])
            nt = nn.split()
            if nn == nq:
                exact.append(cl)
            elif all(any(w == t or w.startswith(t) for w in nt) for t in toks):
                tous.append(cl)
            elif difflib.SequenceMatcher(None, nq, nn).ratio() >= 0.8:
                proches.append(cl)
        for niveau, lst in (('exact', exact), ('tous_les_mots', tous), ('approchant', proches)):
            if lst:
                return {'niveau': niveau, 'clients': lst}
        return {'niveau': 'aucun', 'clients': []}

    @staticmethod
    def _client_court(cl):
        return {k: cl.get(k) for k in ('id', 'name', 'kind', 'ville', 'siren', 'email') if cl.get(k) not in (None, '')}

    def _resoudre_client(self, entity, data, actor, demo):
        """→ (client, None) ou (None, question). Demande si homonyme, absent ou approchant ; crée seulement sur ordre explicite."""
        if data.get('client_id'):
            with self.lock:
                c = self._db(entity)
                try:
                    cl = self._client(c, int(data['client_id']))
                finally:
                    c.close()
            if bool(cl.get('demo')) != bool(demo):
                raise ComptaError('Client hors du jeu de données demandé (réel / [DEMO])', 409)
            return cl, None
        nouveau = data.get('nouveau_client')
        if nouveau:
            nom = nouveau if isinstance(nouveau, str) else (nouveau or {}).get('name')
            kind = (nouveau or {}).get('kind') if isinstance(nouveau, dict) else None
            cl = self.save_client(entity, dict(nouveau if isinstance(nouveau, dict) else {}, name=nom, kind=kind or 'particulier'), actor, demo=demo)
            return cl, None
        nom = txt(data.get('client'), 160)
        if not nom:
            return None, {'question': 'client_manquant', 'message': 'Pour quel client ?'}
        res = self.chercher_clients(entity, nom, demo)
        cands = [self._client_court(x) for x in res['clients']]
        if res['niveau'] == 'aucun':
            return None, {'question': 'client_absent', 'cherche': nom, 'candidats': [],
                          'message': 'Je ne trouve aucun client « %s » chez %s. On le crée ? Il me faut son nom complet, et s\'il s\'agit d\'un particulier ou d\'une entreprise.' % (nom, ENTITES[entity])}
        if len(cands) > 1:
            return None, {'question': 'homonyme', 'cherche': nom, 'candidats': cands,
                          'message': '%d clients correspondent à « %s » : %s. Lequel ?' % (len(cands), nom, ' ; '.join('%s%s' % (x['name'], ' (%s)' % x['ville'] if x.get('ville') else '') for x in cands))}
        if res['niveau'] == 'approchant':
            return None, {'question': 'client_incertain', 'cherche': nom, 'candidats': cands,
                          'message': 'Je ne trouve pas « %s » tel quel. Tu veux dire %s ?' % (nom, cands[0]['name'])}
        return res['clients'][0], None

    def _resume_devis(self, entity, d):
        prof = self.profil(entity, bool(d['demo']))
        with self.lock:
            c = self._db(entity)
            try:
                manq = self._manques_devis(c, d, prof)
            finally:
                c.close()
        lignes = []
        for i, l in enumerate(d['lines'], 1):
            tot = cents(D(l['qty']) * D(l['pu_ht']) * (1 - D(l['remise']) / 100))
            lignes.append({'n': i, 'desc': l['desc'], 'qty': l['qty'], 'pu': eur(cents(D(l['pu_ht']))), 'remise': l['remise'], 'total': eur(tot)})
        info = d.get('prep_info') if isinstance(d.get('prep_info'), dict) else (json.loads(d['prep_info']) if d.get('prep_info') else {})
        cl = d.get('client') or {}
        a_completer = [x for x, k in (('adresse du client', 'address'), ('e-mail du client', 'email')) if not cl.get(k)]
        regime = d['tva_regime']
        total = eur(d['ttc_c']) + (' (HT = TTC, TVA non applicable art. 293 B)' if regime == 'franchise' else ' TTC (%s HT)' % eur(d['ht_c']))
        statut = d.get('prep') or 'brouillon'
        parle = 'Devis pour %s : %s, total %s. Validité jusqu\'au %s.' % (
            cl.get('name', 'client à choisir'), ' ; '.join('%s (%s)' % (l['desc'], l['total']) for l in lignes) or 'aucune ligne',
            total, d.get('valid_until') or '—')
        if manq:
            parle += ' Il manque : %s.' % ', '.join(manq)
        return {'ok': True, 'statut': 'brouillon_pret' if statut == 'a_valider' else statut, 'entity': entity, 'id': d['id'], 'demo': bool(d['demo']),
                'client': self._client_court(cl) if cl else None, 'lignes': lignes, 'total': total, 'valid_until': d.get('valid_until'),
                'delai': d.get('delay_text'), 'regime_tva': regime, 'manquants_avant_validation': manq, 'a_completer_client': a_completer,
                'hypotheses': info.get('hypotheses', []), 'a_dit': parle,
                'suite': 'Affiché dans Compta › « Devis préparés par l\'agent ». Corrections : devis-corriger. Validation : bouton « Valider » (titulaire seul). Rien n\'est envoyé.'}

    def devis_vocal(self, entity, data, actor='agent', demo=False):
        """Brouillon de devis à partir d'une demande parlée déjà structurée par l'agent. Réponse : brouillon prêt OU question à poser."""
        data = data or {}
        self._ent(entity)
        cl, q = self._resoudre_client(entity, data, actor, demo)
        if q:
            return dict(q, ok=True, statut='question')
        hyp = []
        regime = self.profil(entity, demo)['tva_regime']
        lignes = data.get('lignes')
        if not lignes:
            presta = txt(data.get('prestation'), 400)
            if not presta:
                return {'ok': True, 'statut': 'question', 'question': 'prestation_manquante', 'message': 'Quelle prestation faut-il écrire sur le devis ?'}
            if data.get('montant') in (None, ''):
                return {'ok': True, 'statut': 'question', 'question': 'montant_manquant', 'message': 'Quel montant pour « %s » ?' % presta}
            m = D(data['montant'])
            if m <= 0:
                raise ComptaError('Le montant doit être positif')
            qty = D(data.get('quantite'), '1')
            if data.get('ttc') and regime != 'franchise':
                m = (m / (1 + D('20') / 100)).quantize(Decimal('0.01'))
                hyp.append('Montant donné TTC : converti en HT au taux de 20 % (à vérifier)')
            elif regime != 'franchise':
                hyp.append('Montant pris hors taxes ; TVA à 20 % ajoutée (à vérifier)')
            lignes = [{'desc': presta, 'qty': str(qty), 'pu_ht': str(m), 'kind': data.get('kind') or 'service'}]
            if qty != 1 and data.get('montant_total'):
                lignes[0]['pu_ht'] = str((m / qty).quantize(Decimal('0.01')))
        delai = txt(data.get('delai'), 200)
        if not delai and not data.get('service_date'):
            delai = 'Délai à convenir avec le client à l\'acceptation du devis'
            hyp.append('Délai : « à convenir » (à préciser par une correction)')
        if not data.get('valid_until') and not data.get('validite_jours'):
            hyp.append('Validité : %d jours (réglage de l\'émetteur)' % int(self.profil(entity, demo).get('validite_devis_jours') or 30))
        doc = {'type': 'devis', 'client_id': cl['id'], 'lines': lignes, 'delay_text': delai, 'notes': data.get('notes') or '',
               'service_date': data.get('service_date'), 'valid_until': data.get('valid_until')}
        if data.get('validite_jours'):
            doc['valid_until'] = (self.today() + timedelta(days=int(data['validite_jours']))).isoformat()
        d = self.save_doc(entity, doc, actor, demo=demo)
        info = {'source': 'vocal', 'phrase': txt(data.get('phrase'), 500), 'hypotheses': hyp, 'prepare_le': now().isoformat(timespec='seconds')}
        with self.lock:
            c = self._db(entity)
            try:
                c.execute("UPDATE docs SET prep='a_valider', prep_info=? WHERE id=?", (json.dumps(info, ensure_ascii=False), d['id']))
                self._log(c, actor, 'devis_vocal', d['id'], {'phrase': info['phrase'], 'hypotheses': hyp})
                self._snapshot(entity, c, 'devis vocal #%d' % d['id'])
            finally:
                c.close()
        return self._resume_devis(entity, self.document(entity, d['id']))

    def devis_corriger(self, entity, did, ch, actor='agent'):
        """Corrections parlées → modifications structurées d'un brouillon. Annule une validation éventuelle."""
        ch = ch or {}
        d = self.document(entity, did)
        if d['type'] != 'devis' or d['status'] != 'brouillon' or d['locked']:
            raise ComptaError('Seul un devis encore en brouillon se corrige', 409)
        demo = bool(d['demo'])
        lines = [dict(l) for l in d['lines']]
        mods = []

        def idx(key='ligne'):
            n = int(ch.get(key) or 1)
            if not 1 <= n <= len(lines):
                raise ComptaError('Ligne %d inexistante (le devis en a %d)' % (n, len(lines)))
            return n - 1
        if len(lines) > 1 and any(k in ch for k in ('montant', 'prestation', 'quantite', 'remise_pct')) and not ch.get('ligne'):
            return {'ok': True, 'statut': 'question', 'question': 'ligne_ambigue',
                    'message': 'Le devis a %d lignes : laquelle corriger (%s) ?' % (len(lines), ' ; '.join('%d %s' % (i + 1, l['desc']) for i, l in enumerate(lines)))}
        if 'montant' in ch:
            i = idx(); avant = eur(cents(D(lines[i]['pu_ht'])))
            lines[i]['pu_ht'] = str(D(ch['montant']))
            mods.append('Montant ligne %d : %s → %s' % (i + 1, avant, eur(cents(D(ch['montant'])))))
        if ch.get('prestation'):
            i = idx(); mods.append('Prestation ligne %d : « %s » → « %s »' % (i + 1, lines[i]['desc'], txt(ch['prestation'], 400)))
            lines[i]['desc'] = txt(ch['prestation'], 400)
        if 'quantite' in ch:
            i = idx(); mods.append('Quantité ligne %d : %s → %s' % (i + 1, lines[i]['qty'], D(ch['quantite'])))
            lines[i]['qty'] = str(D(ch['quantite']))
        if 'remise_pct' in ch:
            i = idx(); r = D(ch['remise_pct'])
            if not 0 <= r <= 100:
                raise ComptaError('Remise entre 0 et 100 %')
            mods.append('Remise ligne %d : %s %% → %s %%' % (i + 1, lines[i]['remise'], r)); lines[i]['remise'] = str(r)
        if ch.get('ajouter'):
            a = ch['ajouter']
            if not isinstance(a, dict) or not a.get('desc'):
                raise ComptaError('Ligne à ajouter : désignation obligatoire')
            lines.append({'desc': txt(a['desc'], 400), 'qty': str(D(a.get('qty'), '1')), 'pu_ht': str(D(a.get('pu_ht'), '0')), 'kind': a.get('kind') or 'service'})
            mods.append('Ligne ajoutée : « %s » (%s × %s)' % (lines[-1]['desc'], lines[-1]['qty'], eur(cents(D(lines[-1]['pu_ht'])))))
        if ch.get('supprimer_ligne'):
            i = idx('supprimer_ligne')
            if len(lines) == 1:
                raise ComptaError('Un devis garde au moins une ligne')
            mods.append('Ligne supprimée : « %s »' % lines.pop(i)['desc'])
        client_id = d['client_id']
        if any(ch.get(k) for k in ('client', 'client_id', 'nouveau_client')):
            cl, q = self._resoudre_client(entity, ch, actor, demo)
            if q:
                return dict(q, ok=True, statut='question')
            if cl['id'] != client_id:
                mods.append('Client : %s → %s' % ((d.get('client') or {}).get('name', '—'), cl['name'])); client_id = cl['id']
        fields = dict(id=d['id'], type='devis', client_id=client_id, lines=lines, delay_text=d['delay_text'], notes=d['notes'],
                      service_date=d['service_date'], due_date=d['due_date'], valid_until=d['valid_until'], po_number=d['po_number'],
                      delivery_address=d['delivery_address'])
        if ch.get('delai'):
            mods.append('Délai : « %s » → « %s »' % (d['delay_text'] or '—', txt(ch['delai'], 200))); fields['delay_text'] = txt(ch['delai'], 200)
        if ch.get('validite_jours'):
            fields['valid_until'] = (self.today() + timedelta(days=int(ch['validite_jours']))).isoformat()
            mods.append('Validité jusqu\'au %s' % fields['valid_until'])
        if ch.get('valid_until'):
            fields['valid_until'] = ch['valid_until']; mods.append('Validité jusqu\'au %s' % ch['valid_until'])
        if ch.get('service_date'):
            fields['service_date'] = ch['service_date']; mods.append('Début de prestation : %s' % ch['service_date'])
        if ch.get('notes'):
            fields['notes'] = txt(ch['notes'], 1500); mods.append('Note ajoutée')
        if not mods:
            return {'ok': True, 'statut': 'question', 'question': 'rien_a_corriger', 'message': 'Je n\'ai rien compris à corriger. Que faut-il changer ?'}
        was_valid = d.get('prep') == 'valide'
        self.save_doc(entity, fields, actor, demo=demo)
        with self.lock:
            c = self._db(entity)
            try:
                info = json.loads(c.execute('SELECT prep_info FROM docs WHERE id=?', (d['id'],)).fetchone()[0] or '{}')
                info.setdefault('corrections', []).extend(mods)
                for cle, mot in (('delai', 'Délai'), ('validite_jours', 'Validité'), ('valid_until', 'Validité'), ('montant', 'Montant')):
                    if ch.get(cle):                      # une hypothèse corrigée par le titulaire n'est plus une hypothèse
                        info['hypotheses'] = [h for h in info.get('hypotheses', []) if not h.startswith(mot)]
                c.execute("UPDATE docs SET prep=COALESCE(prep,'a_valider') , prep_info=? WHERE id=?", (json.dumps(info, ensure_ascii=False), d['id']))
                c.execute("UPDATE docs SET prep='a_valider' WHERE id=? AND prep IS NOT NULL", (d['id'],))
                self._log(c, actor, 'devis_correction', d['id'], {'modifications': mods})
                self._snapshot(entity, c, 'devis corrigé #%d' % d['id'])
            finally:
                c.close()
        r = self._resume_devis(entity, self.document(entity, d['id']))
        r.update(statut='corrige', modifications=mods, validation_annulee=was_valid)
        r['a_dit'] = 'C\'est modifié : ' + ' ; '.join(mods) + '. ' + r['a_dit']
        return r

    def devis_valider(self, entity, did, actor='human', phrase=''):
        """Validation par le titulaire d'un devis préparé : prêt à être envoyé PAR LUI. N'envoie rien, ne numérote pas."""
        self._guard('devis_valider', actor)
        with self.lock:
            c = self._db(entity)
            try:
                d = self._doc(c, did)
                if d['type'] != 'devis' or d['status'] != 'brouillon' or d.get('prep') not in ('a_valider', 'valide'):
                    raise ComptaError('Ce devis n\'est pas en attente de validation', 409)
                manq = self._manques_devis(c, d, self.profil(entity, bool(d['demo'])))
                if manq:
                    raise ComptaError('Devis incomplet : ' + ', '.join(manq), 422, {'manquants': manq})
                c.execute("UPDATE docs SET prep='valide' WHERE id=?", (d['id'],))
                self._log(c, actor, 'devis_valide', d['id'], {'phrase': txt(phrase, 200)})
                self._snapshot(entity, c, 'devis validé #%d' % d['id'])
            finally:
                c.close()
        return self.document(entity, did)

    def a_valider(self, entity, demo=False, docs=None):
        """Brouillons préparés par l\'agent, en attente de la validation du titulaire (ou validés, pas encore envoyés)."""
        if docs is None:
            docs, _ = self.liste(entity, demo)
        out = []
        for d in docs:
            if d['type'] == 'devis' and d['status'] == 'brouillon' and d.get('prep') in ('a_valider', 'valide'):
                r = self._resume_devis(entity, self.document(entity, d['id']))
                r['prep'] = d['prep']; r['source'] = (d.get('prep_info') or {}).get('source'); r['corrections'] = (d.get('prep_info') or {}).get('corrections', [])
                out.append(r)
        return out

    def _manques_devis(self, c, d, prof):
        m = []
        if not d['client_id']: m.append('client')
        if not d['lines']: m.append('au moins une ligne')
        if any(not l['desc'] for l in d['lines']): m.append('désignation de chaque ligne')
        if not d['delay_text'] and not d['service_date']: m.append('délai ou date de début')
        if not d['demo']:
            m += ['émetteur : ' + x for x in profil_manquants(prof) if x != 'confirmation du titulaire'] + \
                 (['émetteur non confirmé'] if not prof.get('confirme') else [])
        return m

    def _serie(self, entity, kind, demo):
        code = CODES[entity] if demo else (self.profil(entity).get('code') or CODES[entity])
        return ('DEMO-' if demo else '') + '%s-%s' % (kind, code)

    def _attribuer(self, c, entity, d, kind):
        """Prochain numéro de la série, DANS la transaction d'émission (appelé sous self.lock, après BEGIN)."""
        serie = self._serie(entity, kind, bool(d['demo']))
        today = self.today()
        if not c.in_transaction:
            raise RuntimeError('numérotation hors transaction')
        r = c.execute('SELECT last FROM seq WHERE serie=? AND year=?', (serie, today.year)).fetchone()
        last = r[0] if r else 0
        prev = c.execute("SELECT MAX(issue_date) FROM docs WHERE number LIKE ? AND demo=?", (serie + '-%', d['demo'])).fetchone()[0]
        if prev and today.isoformat() < prev:
            raise ComptaError("Ordre chronologique : dernière pièce de la série datée du %s" % prev, 409)
        n = last + 1
        c.execute('INSERT OR REPLACE INTO seq(serie,year,last) VALUES(?,?,?)', (serie, today.year, n))
        return '%s-%d-%04d' % (serie, today.year, n)

    # -------------------------------------------------------- facture
    def convertir(self, entity, did, actor='agent'):
        with self.lock:
            c = self._db(entity)
            try:
                d = self._doc(c, did)
                if d['type'] != 'devis' or d['status'] != 'accepte':
                    raise ComptaError("Seul un devis accepté se convertit en facture", 409)
                ex = c.execute("SELECT id,number,status FROM docs WHERE type='facture' AND ref_id=?", (d['id'],)).fetchone()
                if ex:
                    raise ComptaError('Déjà converti : facture %s' % (ex['number'] or 'brouillon #%d' % ex['id']), 409, {'facture_id': ex['id']})
                ts = now().isoformat(timespec='seconds')
                fid = c.execute('''INSERT INTO docs(type,demo,status,client_id,nature,lines,tva_regime,ht_c,tva_c,ttc_c,tva_detail,notes,po_number,
                    delivery_address,ref_id,ref_number,service_date,created_at,updated_at) VALUES('facture',?,'brouillon',?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                                (d['demo'], d['client_id'], d['nature'], json.dumps(d['lines'], ensure_ascii=False), d['tva_regime'], d['ht_c'],
                                 d['tva_c'], d['ttc_c'], json.dumps(d['tva_detail']), d['notes'], d['po_number'], d['delivery_address'],
                                 d['id'], d['number'], None, ts, ts)).lastrowid
                self._log(c, actor, 'devis_converti', fid, {'devis': d['number'], 'devis_id': d['id']})
                self._snapshot(entity, c, 'devis %s converti' % d['number'])
                return self._doc(c, fid)
            finally:
                c.close()

    def controle_emission(self, entity, d, c=None):
        """(bloquants, alertes) pour une facture ou un avoir sur le point d'être émis."""
        bloc, alertes = [], []
        demo = bool(d['demo'])
        prof = self.profil(entity, demo)
        if not demo:
            bloc += ['émetteur : ' + m for m in profil_manquants(prof)]
        cl = d.get('client')
        if not cl:
            bloc.append('client')
        else:
            if not cl.get('address') and cl.get('kind') == 'particulier':
                bloc.append('adresse du client (particulier)')
            if cl.get('kind') == 'pro':
                if not cl.get('address'): bloc.append('adresse du client')
                if not cl.get('siren'): alertes.append('SIREN du client absent : nouvelle mention obligatoire (service-public F31808, à partir du 01/09/2026)')
        if not d['lines']: bloc.append('au moins une ligne')
        if any(not l['desc'] for l in d['lines']): bloc.append('désignation de chaque ligne')
        if any(D(l['qty']) == 0 for l in d['lines']): bloc.append('quantité nulle')
        if d['type'] == 'facture' and any(D(l['pu_ht']) < 0 for l in d['lines']): bloc.append('prix négatif (utiliser un avoir)')
        if prof['tva_regime'] == 'assujetti' and not prof.get('tva_intra') and d['ht_c'] > 15000:
            bloc.append("n° de TVA du vendeur (facture > 150 € HT)")
        if d['type'] == 'facture' and d['ttc_c'] <= 0:
            alertes.append('Montant nul')
        if cl and cl.get('kind') == 'particulier' and any(l['kind'] == 'bien' for l in d['lines']) and not demo:
            alertes.append('Client particulier : la garantie légale de conformité sera mentionnée')
        if cl and cl.get('kind') == 'particulier' and not prof.get('mediateur') and not demo:
            alertes.append('Médiateur de la consommation non renseigné (client particulier)')
        return bloc, alertes

    def emettre(self, entity, did, actor='human', service_date=None, due_date=None):
        """Numérote, fige et verrouille une facture. Une seule transaction : en cas d'erreur, aucun numéro n'est consommé."""
        self._guard('emettre', actor)
        with self.lock:
            c = self._db(entity)
            try:
                d = self._doc(c, did)
                if d['type'] != 'facture' or d['status'] != 'brouillon':
                    raise ComptaError('Seul un brouillon de facture s\'émet', 409)
                today = self.today()
                prof = self.profil(entity, bool(d['demo']))
                d['client'] = d['client']
                bloc, alertes = self.controle_emission(entity, d)
                sd = txt(service_date, 10) or d['service_date'] or today.isoformat()
                due = txt(due_date, 10) or d['due_date'] or (today + timedelta(days=int(prof.get('delai_jours') or DELAI_FACTURE_J))).isoformat()
                for v in (sd, due):
                    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', v):
                        raise ComptaError('Date invalide (AAAA-MM-JJ)')
                if due < today.isoformat():
                    bloc.append("échéance antérieure à la date d'émission")
                if d['client'] and d['client'].get('kind') == 'pro' and due > (today + timedelta(days=60)).isoformat():
                    alertes.append("Délai > 60 jours à compter de l'émission : plafond légal entre professionnels (C. com. L441-10), à justifier")
                if bloc:
                    raise ComptaError('Émission impossible : ' + ', '.join(bloc), 422, {'bloquants': bloc, 'alertes': alertes})
                lines = normaliser_lignes(d['lines'], prof['tva_regime'])   # le régime de TVA courant s'applique à l'émission
                tot = calculer(lines)
                with self._tx(c):
                    num = self._attribuer(c, entity, d, 'FA')
                    issuer, client = dict(prof), dict(d['client'])
                    fige = dict(d, number=num, issue_date=today.isoformat(), service_date=sd, due_date=due, lines=lines,
                                tva_regime=prof['tva_regime'], ht_c=tot['ht_c'], tva_c=tot['tva_c'], ttc_c=tot['ttc_c'],
                                tva_detail=tot['tva_detail'], nature=nature_operation(lines), issuer_snap=issuer, client_snap=client)
                    ts = now().isoformat(timespec='seconds')
                    c.execute('''UPDATE docs SET status='emise', number=?, issue_date=?, service_date=?, due_date=?, issuer_snap=?, client_snap=?,
                        lines=?, tva_regime=?, ht_c=?, tva_c=?, ttc_c=?, tva_detail=?, nature=?, sha=?, locked=1, issued_at=?, updated_at=? WHERE id=?''',
                              (num, today.isoformat(), sd, due, json.dumps(issuer, ensure_ascii=False), json.dumps(client, ensure_ascii=False),
                               json.dumps(lines, ensure_ascii=False), prof['tva_regime'], tot['ht_c'], tot['tva_c'], tot['ttc_c'],
                               json.dumps(tot['tva_detail']), fige['nature'], self.empreinte(fige), ts, ts, d['id']))
                    self._log(c, actor, 'emise', d['id'], {'number': num, 'ttc_c': tot['ttc_c']})
                out = self._doc(c, d['id'])
                self._archiver_pdf(entity, out)
                self._snapshot(entity, c, 'facture %s émise' % num)
                out['alertes'] = alertes
                return out
            finally:
                c.close()

    @staticmethod
    def empreinte(d):
        base = {k: d.get(k) for k in ('type', 'number', 'issue_date', 'service_date', 'due_date', 'nature', 'lines', 'tva_regime',
                                       'ht_c', 'tva_c', 'ttc_c', 'tva_detail', 'ref_number', 'po_number', 'delivery_address', 'reason', 'notes')}
        base['issuer'] = d.get('issuer_snap'); base['client'] = d.get('client_snap')
        return hashlib.sha256(json.dumps(base, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    def avoir(self, entity, did, reason, lines=None, actor='human'):
        """Avoir total (lines=None) ou partiel (lignes à créditer, montants positifs) sur une facture émise."""
        self._guard('avoir', actor)
        reason = txt(reason, 300)
        if not reason:
            raise ComptaError("Motif de l'avoir obligatoire")
        with self.lock:
            c = self._db(entity)
            try:
                f = self._doc(c, did)
                if f['type'] != 'facture' or f['status'] != 'emise':
                    raise ComptaError("Un avoir se rattache à une facture émise", 409)
                deja = c.execute("SELECT COALESCE(SUM(ttc_c),0) FROM docs WHERE type='avoir' AND ref_id=?", (f['id'],)).fetchone()[0]
                src = f['lines'] if lines is None else normaliser_lignes(lines, f['tva_regime'])
                neg = []
                for l in src:
                    l = dict(l); l['qty'] = str(-abs(D(l['qty']))); neg.append(l)
                tot = calculer(neg)
                if f['ttc_c'] + deja + tot['ttc_c'] < 0:
                    raise ComptaError("L'avoir dépasse le montant restant de la facture", 409)
                today = self.today()
                with self._tx(c):
                    num = self._attribuer(c, entity, dict(f), 'AV')
                    ts = now().isoformat(timespec='seconds')
                    fige = {'type': 'avoir', 'number': num, 'issue_date': today.isoformat(), 'service_date': today.isoformat(), 'due_date': None,
                            'nature': f['nature'], 'lines': neg, 'tva_regime': f['tva_regime'], 'ht_c': tot['ht_c'], 'tva_c': tot['tva_c'],
                            'ttc_c': tot['ttc_c'], 'tva_detail': tot['tva_detail'], 'ref_number': f['number'], 'po_number': None,
                            'delivery_address': None, 'reason': reason, 'notes': None, 'issuer_snap': f['issuer_snap'], 'client_snap': f['client_snap']}
                    aid = c.execute('''INSERT INTO docs(type,demo,status,number,client_id,client_snap,issuer_snap,issue_date,service_date,nature,lines,tva_regime,
                        ht_c,tva_c,ttc_c,tva_detail,ref_id,ref_number,reason,sha,locked,created_at,updated_at,issued_at)
                        VALUES('avoir',?,'emise',?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?,?)''',
                                    (f['demo'], num, f['client_id'], json.dumps(f['client_snap'], ensure_ascii=False),
                                     json.dumps(f['issuer_snap'], ensure_ascii=False), today.isoformat(), today.isoformat(), f['nature'],
                                     json.dumps(neg, ensure_ascii=False), f['tva_regime'], tot['ht_c'], tot['tva_c'], tot['ttc_c'],
                                     json.dumps(tot['tva_detail']), f['id'], f['number'], reason, self.empreinte(fige), ts, ts, ts)).lastrowid
                    self._log(c, actor, 'avoir', aid, {'number': num, 'facture': f['number'], 'ttc_c': tot['ttc_c'], 'motif': reason})
                out = self._doc(c, aid)
                self._archiver_pdf(entity, out)
                self._snapshot(entity, c, 'avoir %s' % num)
                return out
            finally:
                c.close()

    def envoye(self, entity, did, actor='human', canal='manuel'):
        """Le titulaire confirme qu'il a envoyé la pièce au client (l'outil, lui, n'envoie rien)."""
        self._guard('envoye', actor)
        with self.lock:
            c = self._db(entity)
            try:
                d = self._doc(c, did)
                if not d['locked']:
                    raise ComptaError("Émettre d'abord la pièce", 409)
                if c.execute("SELECT 1 FROM events WHERE action='envoi_valide' AND doc_id=?", (d['id'],)).fetchone():
                    return d
                self._log(c, actor, 'envoi_valide', d['id'], {'canal': txt(canal, 40)})
                self._snapshot(entity, c, 'envoi validé %s' % d['number'])
                return self._doc(c, d['id'])
            finally:
                c.close()

    # -------------------------------------------------------- encaissements
    def paiement(self, entity, did, amount, date_=None, mode='virement', ref='', actor='human', note=''):
        self._guard('paiement', actor)
        if mode not in MODES:
            raise ComptaError('Mode de paiement : ' + ', '.join(MODES))
        amt = cents(D(amount))
        if amt <= 0:
            raise ComptaError('Montant positif obligatoire')
        with self.lock:
            c = self._db(entity)
            try:
                d = self._doc(c, did)
                if d['type'] != 'facture' or d['status'] != 'emise':
                    raise ComptaError('Encaissement : facture émise seulement', 409)
                day = txt(date_, 10) or self.today().isoformat()
                if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', day) or day > self.today().isoformat() or day < d['issue_date']:
                    raise ComptaError("Date d'encaissement : entre l'émission et aujourd'hui")
                s = self._solde(c, d)
                if amt > s['solde_c']:
                    raise ComptaError('Encaissement supérieur au solde (%s)' % eur(s['solde_c']), 409)
                pid = c.execute('INSERT INTO payments(doc_id,date,amount_c,mode,ref,note,demo,created_at) VALUES(?,?,?,?,?,?,?,?)',
                                (d['id'], day, amt, mode, txt(ref, 80), txt(note, 200), d['demo'], now().isoformat(timespec='seconds'))).lastrowid
                self._log(c, actor, 'paiement', d['id'], {'payment_id': pid, 'amount_c': amt, 'mode': mode})
                self._snapshot(entity, c, 'encaissement %s' % d['number'])
                return self._doc_vue(c, self._doc(c, d['id']))
            finally:
                c.close()

    def annuler_paiement(self, entity, payment_id, motif, actor='human'):
        self._guard('paiement_annuler', actor)
        if not txt(motif):
            raise ComptaError('Motif obligatoire')
        with self.lock:
            c = self._db(entity)
            try:
                p = c.execute('SELECT * FROM payments WHERE id=?', (int(payment_id),)).fetchone()
                if not p or p['amount_c'] <= 0:
                    raise ComptaError('Encaissement introuvable ou déjà une écriture inverse', 404)
                if c.execute("SELECT 1 FROM payments WHERE note=?", ('inverse de #%d' % p['id'],)).fetchone():
                    raise ComptaError('Déjà annulé', 409)
                c.execute('INSERT INTO payments(doc_id,date,amount_c,mode,ref,note,demo,created_at) VALUES(?,?,?,?,?,?,?,?)',
                          (p['doc_id'], self.today().isoformat(), -p['amount_c'], p['mode'], p['ref'], 'inverse de #%d' % p['id'], p['demo'],
                           now().isoformat(timespec='seconds')))
                self._log(c, actor, 'paiement_annule', p['doc_id'], {'payment_id': p['id'], 'motif': txt(motif, 200)})
                self._snapshot(entity, c, 'encaissement annulé')
                return self._doc_vue(c, self._doc(c, p['doc_id']))
            finally:
                c.close()

    def _solde(self, c, d):
        pay = c.execute('SELECT COALESCE(SUM(amount_c),0) FROM payments WHERE doc_id=?', (d['id'],)).fetchone()[0]
        av = c.execute("SELECT COALESCE(SUM(ttc_c),0) FROM docs WHERE type='avoir' AND ref_id=?", (d['id'],)).fetchone()[0]
        net = d['ttc_c'] + av
        return {'paye_c': pay, 'avoirs_c': av, 'net_c': net, 'solde_c': net - pay}

    # -------------------------------------------------------- vues
    def urgence_facture(self, d, solde_c):
        if d['type'] != 'facture' or d['status'] != 'emise' or solde_c <= 0:
            return 'vert', None, 0
        retard = (self.today() - date.fromisoformat(d['due_date'])).days
        if retard >= RELANCE_ROUGE_J:
            return 'rouge', 'Relancer fermement (retard %d j)' % retard, retard
        if retard >= RELANCE_ORANGE_J:
            return 'orange', 'Relancer (retard %d j)' % retard, retard
        if -retard <= ECHEANCE_PROCHE_J:
            return 'orange', 'Échéance dans %d j' % -retard, retard
        return 'vert', None, retard

    def urgence_devis(self, d, c):
        if d['type'] != 'devis' or d['status'] != 'envoye':
            return 'vert', None
        ev = c.execute("SELECT ts FROM events WHERE action='devis_envoye' AND doc_id=? ORDER BY id DESC LIMIT 1", (d['id'],)).fetchone()
        age = (self.today() - (datetime.fromisoformat(ev[0]).date() if ev else date.fromisoformat(d['issue_date']))).days
        if age >= DEVIS_ROUGE_J: return 'rouge', 'Relancer le devis (%d j sans réponse)' % age
        if age >= DEVIS_ORANGE_J: return 'orange', 'Relancer le devis (%d j sans réponse)' % age
        return 'vert', None

    def _doc_vue(self, c, d):
        d = dict(d)
        d['pdf'] = True
        if d['type'] == 'facture' and d['status'] == 'emise':
            s = self._solde(c, d)
            d.update(s)
            d['paiements'] = [dict(r) for r in c.execute('SELECT * FROM payments WHERE doc_id=? ORDER BY id', (d['id'],))]
            d['statut_paiement'] = 'payee' if s['solde_c'] <= 0 else ('partielle' if s['paye_c'] > 0 else 'impayee')
            d['urgence'], d['relance'], d['retard_j'] = self.urgence_facture(d, s['solde_c'])
        elif d['type'] == 'devis':
            d['urgence'], d['relance'] = self.urgence_devis(d, c)
            if d['status'] == 'envoye' and d['valid_until'] and d['valid_until'] < self.today().isoformat():
                d['expire'] = True
        d['envoye_au_client'] = bool(c.execute("SELECT 1 FROM events WHERE action IN ('envoi_valide','devis_envoye') AND doc_id=?", (d['id'],)).fetchone()) if d['locked'] or d['type'] == 'devis' else False
        d['facture_liee'] = None
        if d['type'] == 'devis':
            f = c.execute("SELECT id,number,status FROM docs WHERE type='facture' AND ref_id=?", (d['id'],)).fetchone()
            d['facture_liee'] = dict(f) if f else None
        d['verrouille'] = bool(d['locked'])
        try:
            d['prep_info'] = json.loads(d.get('prep_info') or 'null')
        except ValueError:
            d['prep_info'] = None
        return d

    def liste(self, entity, demo=False):
        with self.lock:
            c = self._db(entity)
            try:
                rows = c.execute('SELECT * FROM docs WHERE demo=? ORDER BY id DESC', (1 if demo else 0,)).fetchall()
                docs = [self._doc_vue(c, self._decode(c, r)) for r in rows]
                clients = [dict(r) for r in c.execute('SELECT * FROM clients WHERE demo=? AND archived=0 ORDER BY name', (1 if demo else 0,))]
                for d in docs:           # allégement : la liste n'a pas besoin des instantanés complets
                    d.pop('issuer_snap', None); d.pop('client_snap', None)
                return docs, clients
            finally:
                c.close()

    def document(self, entity, did):
        with self.lock:
            c = self._db(entity)
            try:
                return self._doc_vue(c, self._doc(c, did))
            finally:
                c.close()

    def tableau(self, entity, demo=False, docs=None):
        if docs is None:
            docs, _ = self.liste(entity, demo)
        an = self.today().year
        with self.lock:
            c = self._db(entity)
            try:
                pays = c.execute('SELECT date,amount_c FROM payments WHERE demo=?', (1 if demo else 0,)).fetchall()
            finally:
                c.close()
        mois = self.today().strftime('%Y-%m')
        enc_an = sum(p['amount_c'] for p in pays if p['date'][:4] == str(an))
        enc_mois = sum(p['amount_c'] for p in pays if p['date'][:7] == mois)
        factures = [d for d in docs if d['type'] == 'facture' and d['status'] == 'emise']
        impayes = [d for d in factures if d['solde_c'] > 0]
        impayes.sort(key=lambda d: (-RANG[d['urgence']], d['due_date']))
        devis_att = [d for d in docs if d['type'] == 'devis' and d['status'] == 'envoye']
        a_envoyer = [d for d in docs if d['type'] in ('facture', 'avoir') and d['locked'] and not d['envoye_au_client']]
        relances = [{'id': d['id'], 'number': d['number'], 'client': (d['client'] or {}).get('name', ''), 'urgence': d['urgence'],
                     'action': d['relance'], 'solde_c': d['solde_c'], 'echeance': d['due_date']} for d in impayes if d['relance']]
        relances += [{'id': d['id'], 'number': d['number'], 'client': (d['client'] or {}).get('name', ''), 'urgence': d['urgence'],
                      'action': d['relance'], 'solde_c': d['ttc_c'], 'echeance': d['valid_until']} for d in devis_att if d['relance']]
        relances.sort(key=lambda r: -RANG[r['urgence']])
        glob = max([r['urgence'] for r in relances] + ['vert'], key=lambda u: RANG[u])
        brouillons = [d for d in docs if d['status'] == 'brouillon']
        return {'ca_encaisse_annee_c': enc_an, 'ca_encaisse_mois_c': enc_mois, 'annee': an,
                'facture_annee_ttc_c': sum(d['net_c'] for d in factures if (d['issue_date'] or '')[:4] == str(an)),
                'impayes_c': sum(d['solde_c'] for d in impayes), 'impayes_n': len(impayes),
                'devis_attente_c': sum(d['ttc_c'] for d in devis_att), 'devis_attente_n': len(devis_att),
                'a_envoyer_n': len(a_envoyer), 'brouillons_n': len(brouillons), 'relances': relances,
                'seuils': self.seuils(entity, enc_an, demo),
                'urgence': glob, 'urgence_libelle': URGENCES[glob],
                'compteurs': {u: sum(1 for r in relances if r['urgence'] == u) for u in ('rouge', 'orange')}}

    def seuils(self, entity, enc_an_c, demo=False):
        """CA encaissé cumulé de l'année face aux seuils de la franchise en base de TVA et de la micro-entreprise.
        Orange dès 80 % du seuil, rouge dès qu'il est atteint. Information : ne remplace pas la déclaration ni le SIE."""
        prof = self.profil(entity, demo)
        an = self.today().year
        act = prof.get('activite') if prof.get('activite') in ('services', 'vente', 'mixte') else 'services'
        cle = 'vente' if act == 'vente' else 'services'      # mixte : seuil des services (le plus strict) en l'absence de ventilation
        jauges = []

        def niveau(cumul, seuil):
            return 'rouge' if cumul >= seuil else 'orange' if cumul >= seuil * SEUIL_ORANGE else 'vert'
        prorata, debut = 1.0, None
        if prof.get('debut_activite') and re.fullmatch(r'\d{4}-\d{2}-\d{2}', prof['debut_activite']):
            debut = date.fromisoformat(prof['debut_activite'])
            if debut.year == an:
                prorata = ((date(an, 12, 31) - debut).days + 1) / (366 if an % 4 == 0 else 365)
        if prof['tva_regime'] == 'franchise':
            base, maj = SEUILS_FRANCHISE[cle]
            note = ''
            if prorata < 1:
                base, maj = int(round(base * prorata)), int(round(maj * prorata))
                note = ' · plafonds ajustés au prorata (début d\'activité le %s)' % debut.strftime('%d/%m/%Y')
            u = niveau(enc_an_c, base)
            if enc_an_c > maj:
                msg = 'Seuil majoré dépassé : la TVA est due dès le jour du dépassement. Prévenir le SIE et facturer la TVA.'
            elif enc_an_c >= base:
                msg = 'Seuil de base atteint : la TVA s\'applique dès le 1er janvier %d si l\'année finit au-dessus (dès le dépassement du seuil majoré).' % (an + 1)
            elif u == 'orange':
                msg = 'Proche du seuil de la franchise en base de TVA.'
            else:
                msg = 'Franchise en base de TVA (art. 293 B) : marge confortable.'
            jauges.append({'id': 'franchise', 'titre': 'Franchise en base de TVA', 'seuil_c': base, 'seuil_majore_c': maj,
                           'cumul_c': enc_an_c, 'pct': round(100.0 * enc_an_c / base, 1) if base else 0.0, 'urgence': u,
                           'message': msg + note})
        if prof.get('micro'):
            seuil = SEUILS_MICRO[cle]
            u = niveau(enc_an_c, seuil)
            msg = {'rouge': 'Plafond micro atteint : le passage au régime réel se joue sur N-1 / N-2 ; voir le SIE ou l\'expert-comptable.',
                   'orange': 'Proche du plafond de la micro-entreprise.',
                   'vert': 'Régime micro-entrepreneur : marge confortable.'}[u]
            jauges.append({'id': 'micro', 'titre': 'Plafond micro-entreprise', 'seuil_c': seuil, 'seuil_majore_c': None,
                           'cumul_c': enc_an_c, 'pct': round(100.0 * enc_an_c / seuil, 1), 'urgence': u, 'message': msg})
        return {'activite': act, 'jauges': jauges, 'a_confirmer': 'Régime à confirmer sur impots.gouv.fr (espace professionnel).',
                'sources': ['impots.gouv.fr — micro-entrepreneur et TVA (18/11/2026)', 'impots.gouv.fr — seuils micro (14/10/2026)', 'service-public F21746']}

    def etat(self, entity, demo=False):
        docs, clients = self.liste(entity, demo)
        pe = self.profil_etat(entity)
        return {'entity': entity, 'nom': ENTITES[entity], 'demo': demo, 'docs': docs, 'clients': clients,
                'tableau': self.tableau(entity, demo, docs), 'a_valider': self.a_valider(entity, demo, docs), 'profil': pe['profil'], 'manquants': pe['manquants'], 'pret': pe['pret'],
                'regime': self.profil(entity, demo)['tva_regime'], 'a_demo': self._a_demo(entity), 'serie': self._serie(entity, 'FA', demo)}

    def resume(self):
        """Pastilles des deux entités (onglet) : jamais de contenu d'une entité dans l'autre."""
        out = []
        for e in ENTITES:
            t = self.tableau(e, False)
            out.append({'id': e, 'nom': ENTITES[e], 'urgence': t['urgence'], 'impayes_n': t['impayes_n'], 'relances_n': len(t['relances']),
                        'a_valider_n': len(self.a_valider(e, False))})
        return out

    def _a_demo(self, entity):
        with self.lock:
            c = self._db(entity)
            try:
                return bool(c.execute('SELECT 1 FROM docs WHERE demo=1 LIMIT 1').fetchone() or c.execute('SELECT 1 FROM clients WHERE demo=1 LIMIT 1').fetchone())
            finally:
                c.close()

    # -------------------------------------------------------- relance (texte seulement)
    def relance_texte(self, entity, did):
        with self.lock:
            c = self._db(entity)
            try:
                d = self._doc_vue(c, self._doc(c, did))
            finally:
                c.close()
        cl = d.get('client') or {}
        iss = d.get('issuer_snap') or self.profil(entity, bool(d['demo']))
        sig = iss.get('nom_commercial') or iss.get('nom') or ENTITES[entity]
        if d['type'] == 'devis':
            corps = ("Bonjour,\n\nJe me permets de revenir vers vous au sujet du devis %s (%s TTC), valable jusqu'au %s. "
                     "Souhaitez-vous le valider, ou avez-vous des questions ?\n\nCordialement,\n%s") % (
                d['number'], eur(d['ttc_c']), d['valid_until'] or '—', sig)
            return {'objet': 'Devis %s — suite' % d['number'], 'corps': corps, 'envoye': False}
        pro = cl.get('kind') == 'pro'
        corps = ("Bonjour,\n\nSauf erreur de ma part, la facture %s du %s (%s TTC, échéance %s) reste impayée à ce jour (solde %s). "
                 "Merci de procéder au règlement dans les meilleurs délais.") % (
            d['number'], d['issue_date'], eur(d['ttc_c']), d['due_date'], eur(d['solde_c']))
        if pro and d.get('retard_j', 0) > 0:
            corps += (" Des pénalités de retard sont exigibles dès le lendemain de l'échéance, ainsi qu'une indemnité forfaitaire de 40 € "
                      "pour frais de recouvrement (articles L441-10 et D441-5 du code de commerce).")
        corps += "\n\nSi le paiement a été effectué entre-temps, merci de ne pas tenir compte de ce message.\n\nCordialement,\n" + sig
        return {'objet': 'Facture %s — rappel de paiement' % d['number'], 'corps': corps, 'envoye': False,
                'note': 'Texte préparé. Rien n\'est envoyé : validation du titulaire avant tout envoi.'}

    # -------------------------------------------------------- PDF / Factur-X
    def _pieces(self, entity, did):
        with self.lock:
            c = self._db(entity)
            try:
                d = self._doc(c, did)
                prof = d['issuer_snap'] or self.profil(entity, bool(d['demo']))
                return d, prof
            finally:
                c.close()

    def pdf(self, entity, did, facturx=False):
        d, prof = self._pieces(entity, did)
        return compta_pdf.rendre(d, self._avec_logo(entity, prof), facturx=facturx)

    def facturx_xml(self, entity, did):
        d, prof = self._pieces(entity, did)
        if d['type'] == 'devis':
            raise ComptaError("Factur-X : factures et avoirs seulement", 409)
        return compta_pdf.cii_xml(d, prof)

    def _archiver_pdf(self, entity, d):
        try:
            dest = self.root / entity / 'pieces'
            dest.mkdir(parents=True, exist_ok=True)
            (dest / (d['number'] + '.pdf')).write_bytes(compta_pdf.rendre(d, self._avec_logo(entity, d['issuer_snap']), facturx=False))
        except Exception:
            pass

    # -------------------------------------------------------- exports / contrôle
    def recettes_csv(self, entity, annee=None, demo=False):
        """Livre des recettes (micro) : date, client, pièce, montant, mode ; espèces distinguées. Ajouts seuls."""
        with self.lock:
            c = self._db(entity)
            try:
                rows = c.execute('''SELECT p.id,p.date,p.amount_c,p.mode,p.ref,p.note,d.number,d.client_snap,d.client_id FROM payments p
                    JOIN docs d ON d.id=p.doc_id WHERE p.demo=? ORDER BY p.date,p.id''', (1 if demo else 0,)).fetchall()
            finally:
                c.close()
        out = io.StringIO()
        w = csv.writer(out, delimiter=';')
        w.writerow(['date', 'origine (client)', 'pièce justificative', 'montant TTC', 'mode', 'espèces', 'référence', 'note'])
        for r in rows:
            if annee and not r['date'].startswith(str(annee)):
                continue
            cl = json.loads(r['client_snap'] or '{}')
            w.writerow([r['date'], cl.get('name', ''), r['number'], '%.2f' % (r['amount_c'] / 100), r['mode'],
                        'oui' if r['mode'] == 'especes' else 'non', r['ref'], r['note']])
        return out.getvalue()

    def controle(self, entity):
        """Relit la chaîne : numéros continus par série et par année, doublons, empreintes, dates chronologiques."""
        problemes, n = [], 0
        with self.lock:
            c = self._db(entity)
            try:
                rows = c.execute("SELECT * FROM docs WHERE number IS NOT NULL ORDER BY id").fetchall()
                series = {}
                for r in rows:
                    d = self._decode(c, r)
                    n += 1
                    if d['locked'] and self.empreinte(d) != d['sha']:
                        problemes.append('Empreinte différente : %s' % d['number'])
                    m = re.fullmatch(r'(.+)-(\d{4})-(\d{4})', d['number'])
                    if not m:
                        problemes.append('Numéro mal formé : %s' % d['number']); continue
                    series.setdefault((m.group(1), int(m.group(2))), []).append((int(m.group(3)), d['issue_date'], d['number']))
                for (serie, an), lst in series.items():
                    lst.sort()
                    for i, (num, dt, nb) in enumerate(lst, 1):
                        if num != i:
                            problemes.append('Trou dans la série %s-%d : attendu %04d, trouvé %s' % (serie, an, i, nb)); break
                    dates = [dt for _, dt, _ in lst]
                    if dates != sorted(dates):
                        problemes.append('Ordre des dates non chronologique dans %s-%d' % (serie, an))
            finally:
                c.close()
        return {'ok': not problemes, 'pieces_numerotees': n, 'problemes': problemes, 'series': sorted('%s-%d' % k for k in series)}

    # -------------------------------------------------------- sauvegarde versionnée
    def _snapshot(self, entity, c, message):
        """Export JSON + commit git local. Ne bloque jamais l'opération en cas d'échec de git."""
        try:
            d = self.root / entity
            data = {'entity': entity, 'schema': SCHEMA_VERSION,
                    'emetteur': json.loads(c.execute("SELECT v FROM meta WHERE k='emetteur'").fetchone()[0]),
                    'clients': [dict(r) for r in c.execute('SELECT * FROM clients ORDER BY id')],
                    'docs': [dict(r) for r in c.execute('SELECT * FROM docs ORDER BY id')],
                    'payments': [dict(r) for r in c.execute('SELECT * FROM payments ORDER BY id')],
                    'seq': [dict(r) for r in c.execute('SELECT * FROM seq')],
                    'events': [dict(r) for r in c.execute('SELECT * FROM events ORDER BY id')]}
            tmp = d / 'export.json.tmp'
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True))
            os.replace(tmp, d / 'export.json')
            if not self.git:
                return
            g = self.root / '.git'
            env = dict(os.environ, GIT_AUTHOR_NAME='Agent Core Compta', GIT_AUTHOR_EMAIL='compta@localhost',
                       GIT_COMMITTER_NAME='Agent Core Compta', GIT_COMMITTER_EMAIL='compta@localhost')
            run = lambda *a: subprocess.run(('git',) + a, cwd=str(self.root), env=env, capture_output=True, timeout=20)
            if not g.exists():
                run('init', '-q')
                (self.root / '.gitignore').write_text('*.db\n*.db-wal\n*.db-shm\n*.tmp\n')
            run('add', '-A')
            run('commit', '-q', '-m', '%s : %s' % (entity, message))
        except Exception:
            pass

    def sauvegarder(self, dest):
        """Copie cohérente des bases (API de sauvegarde SQLite) + export git, dans `dest`."""
        dest = Path(dest); dest.mkdir(parents=True, exist_ok=True)
        out = []
        for e in ENTITES:
            with self.lock:
                src = self._db(e)
                try:
                    tgt = sqlite3.connect(str(dest / ('%s-%s.db' % (e, now().strftime('%Y%m%d-%H%M%S')))))
                    src.backup(tgt)
                    ok = tgt.execute('PRAGMA integrity_check').fetchone()[0]
                    tgt.close()
                    out.append({'entity': e, 'integrity': ok})
                finally:
                    src.close()
        return out

    # -------------------------------------------------------- démo
    def demo_charger(self, entity, actor='human'):
        """Jeu de démonstration marqué [DEMO] (émetteur fictif, série DEMO-…). Ne touche jamais aux données réelles."""
        with self.lock:
            if self._a_demo(entity):
                raise ComptaError('La démo est déjà chargée', 409)
            t = self.today()
            cl_pro = self.save_client(entity, {'name': '[DEMO] Atelier Martin SARL', 'kind': 'pro', 'siren': '123456789',
                                              'address': '12 rue des Essais', 'cp': '16000', 'ville': 'Angoulême', 'email': 'demo-martin@example.invalid'}, actor, demo=True)
            cl_par = self.save_client(entity, {'name': '[DEMO] Camille Durand', 'kind': 'particulier', 'address': '3 impasse du Test',
                                              'cp': '16000', 'ville': 'Angoulême', 'email': 'demo-durand@example.invalid'}, actor, demo=True)
            ligne = lambda desc, q, pu, k='service': {'desc': desc, 'qty': q, 'pu_ht': pu, 'tva': '20', 'kind': k}
            # 1. facture payée
            f1 = self.save_doc(entity, {'type': 'facture', 'client_id': cl_pro['id'], 'lines': [ligne('[DEMO] Prestation de conception', '2', '450')]}, actor, demo=True)
            self._demo_emettre(entity, f1['id'], t - timedelta(days=50))
            self.paiement_demo(entity, f1['id'], t - timedelta(days=30))
            # 2. facture en retard de 20 jours → rouge
            f2 = self.save_doc(entity, {'type': 'facture', 'client_id': cl_pro['id'], 'lines': [ligne('[DEMO] Série de 50 pièces', '50', '12.4', 'bien')]}, actor, demo=True)
            self._demo_emettre(entity, f2['id'], t - timedelta(days=50))
            # 3. facture en retard de 5 jours → orange
            f3 = self.save_doc(entity, {'type': 'facture', 'client_id': cl_par['id'], 'lines': [ligne('[DEMO] Impression 3D sur mesure', '1', '85', 'bien')]}, actor, demo=True)
            self._demo_emettre(entity, f3['id'], t - timedelta(days=35))
            # 4. devis envoyé il y a 16 jours → orange
            q1 = self.save_doc(entity, {'type': 'devis', 'client_id': cl_pro['id'], 'delay_text': '2 semaines après acceptation',
                                        'lines': [ligne('[DEMO] Étude de faisabilité', '1', '600')]}, actor, demo=True)
            self._ts_override = now() - timedelta(days=16)
            try:
                self.devis_statut(entity, q1['id'], 'envoye', 'human')
            finally:
                self._ts_override = None
            # 5. devis brouillon
            self.save_doc(entity, {'type': 'devis', 'client_id': cl_par['id'], 'delay_text': '1 semaine', 'lines': [ligne('[DEMO] Prototype', '1', '120', 'bien')]}, actor, demo=True)
        return self.etat(entity, True)

    def _demo_emettre(self, entity, did, jour):
        """Émission datée dans le passé : réservé aux données de démo (jamais exposé à l'API)."""
        real = self._today
        self._today = jour
        try:
            self.emettre(entity, did, 'human', due_date=(jour + timedelta(days=30)).isoformat())
        finally:
            self._today = real

    def paiement_demo(self, entity, did, jour):
        real = self._today
        self._today = jour
        try:
            self.paiement(entity, did, '1080', jour.isoformat(), 'virement', 'DEMO', 'human')
        finally:
            self._today = real

    def demo_retirer(self, entity, actor='human'):
        with self.lock:
            c = self._db(entity)
            try:
                c.execute('DELETE FROM payments WHERE demo=1')
                c.execute('DELETE FROM docs WHERE demo=1')
                c.execute('DELETE FROM clients WHERE demo=1')
                self._log(c, actor, 'demo_retiree')
                self._snapshot(entity, c, 'démo retirée')
            finally:
                c.close()
        return self.etat(entity, False)
