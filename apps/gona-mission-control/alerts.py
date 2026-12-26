"""Alertes pour l'appli Android (notifications natives) : une seule source, déjà filtrée, pour trois catégories.

Catégories (canaux Android) :
- `report` : compte rendu à lire (non lu pour le propriétaire, même état que la pastille « Comptes rendus ») ;
- `atoi`   : « À toi » à compléter (lot de questions QCM, geste, décision de carte, question GONA) ;
- `gona`   : message de GONA à Thibaud (réponse finale du fil, jamais un flux partiel).

Règles :
- état (`report`, `atoi`) : la liste complète de ce qui attend encore ; ce qui est lu ou traité ailleurs disparaît (le téléphone retire alors
  sa notification). Chaque élément a un identifiant stable : le téléphone n'alerte qu'une fois par identifiant ;
- événement (`gona`) : seulement les messages arrivés après `since` (sans `since` : 30 s au plus, rangés dans le repère de départ du téléphone) ;
- exclus : messages de Thibaud, échanges de la voix directe (Live), tours échoués ou interrompus, réponses déjà livrées sur Telegram,
  marqueurs de silence, notices internes (points d'étape, cartes qui attendent : déjà dans « À toi »), données de recette ;
- confidentialité : titres et aperçus courts, secrets masqués ; la version écran verrouillé est faite côté téléphone (sans contenu) ;
- une source en panne omet sa catégorie (`partial`) : le téléphone ne retire rien et ne baseline rien pour elle.
Bibliothèque standard seulement.
"""
import hashlib
import re
import sqlite3
import time
from contextlib import closing

GONA_WINDOW = 6 * 3600        # un message plus ancien n'alerte jamais (téléphone éteint, réseau coupé)
OVERLAP = 30.0                # recouvrement de `since` ; le téléphone dédoublonne par identifiant
MAX_ITEMS = 40                # par catégorie
TEXT_MAX = 140
TITLE_MAX = 90
SILENT_RE = re.compile(r'^\s*[\[\(]?\s*(SILENT|NO[_ ]REPLY|HEARTBEAT_OK)\s*[\]\)]?\s*\.?\s*$', re.I)
FAILED_PREFIX = 'Le tour a échoué'
SECRET_RES = (
    re.compile(r'(?i)\b(bearer|token|jeton|password|mot de passe|mdp|secret|api[_ -]?key|clé)\s*[:=]?\s*\S{6,}'),
    re.compile(r'\b(sk|pk|ghp|gho|xox[bap]|AKIA)[-_A-Za-z0-9]{12,}'),
    re.compile(r'\b[A-Fa-f0-9]{32,}\b'),
    re.compile(r'\b[A-Za-z0-9_\-]{40,}\b'),
    re.compile(r'(?i)\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}'),
)
URL_RE = re.compile(r'https?://\S+')


def clean(text, limit):
    """Une ligne, sans balisage ni lien, secrets masqués, tronquée."""
    t = str(text or '')
    t = re.sub(r'[`*_#>]+', '', t)
    t = URL_RE.sub('(lien)', t)
    for rx in SECRET_RES:
        t = rx.sub('…', t)
    t = ' '.join(t.split())
    return t if len(t) <= limit else t[:limit - 1].rstrip() + '…'


def _h(*parts):
    return hashlib.sha1('|'.join(str(p) for p in parts).encode('utf-8')).hexdigest()[:10]


class Alerts:
    def __init__(self, db_path, report_items, unread_keys, qcm_items, gestes, questions, clock=time.time):
        """db_path : chat.db (messages, submissions). Sources injectées (testables) :
        report_items() -> {clé: item de compte rendu} ; unread_keys(user) -> [clés non lues] ; qcm_items() -> [items QCM] ;
        gestes() -> {'groupes':[{'gestes':[…]}], 'decisions':[…]} ; questions() -> [(num, texte)]."""
        self.db_path = str(db_path)
        self.report_items = report_items
        self.unread_keys = unread_keys
        self.qcm_items = qcm_items
        self.gestes = gestes
        self.questions = questions
        self.clock = clock

    # ---- catégories ---------------------------------------------------------------------------------------------
    def reports(self, user):
        items = self.report_items()
        out = []
        for k in self.unread_keys(user):
            it = items.get(k)
            if not it or (it.get('ref') or {}).get('recette'):
                continue
            if it.get('empty'):   # historique sans contenu conservé : jamais une alerte
                continue
            ref = it.get('ref') or {}
            task = it.get('task') or ref.get('task')
            titre = clean(it.get('title') or it.get('source') or 'Compte rendu', TITLE_MAX) or 'Compte rendu'
            echec = it.get('state') == 'failed'
            out.append({'id': 'report:' + k, 'cat': 'report', 'ts': it['ts'], 'title': ('Échec · ' if echec else '') + titre,
                        'text': '', 'target': {'view': 'reports', 'key': k, 'task': task if isinstance(task, str) and re.fullmatch(r't_[0-9a-f]{8,32}', task) else None,
                                               'board': ref.get('board') if isinstance(ref.get('board'), str) else None}})
        out.sort(key=lambda i: -i['ts'])
        return out[:MAX_ITEMS]

    def atoi(self):
        """Renvoie (éléments, incomplet) : une sous-source en panne n'efface pas les autres ; `incomplet` empêche tout retrait côté téléphone."""
        out, now, incomplet = [], self.clock(), False
        try:
            lots = {}
            for q in self.qcm_items() or []:
                lots.setdefault(q.get('set'), []).append(q)
            for sid, qs in lots.items():
                if not sid:
                    continue
                titre = clean(qs[0].get('titre') or 'Questions', TITLE_MAX)
                n = len(qs)
                out.append({'id': 'atoi:qcm:' + str(sid), 'cat': 'atoi', 'ts': now, 'title': 'À toi · ' + titre,
                            'text': '%d question%s à compléter' % (n, 's' if n > 1 else ''), 'target': {'view': 'pdca', 'item': 'qcm'}})
        except Exception:
            incomplet = True
        try:
            g = self.gestes() or {}
            for gr in g.get('groupes') or []:
                for x in gr.get('gestes') or []:
                    if not x.get('id'):
                        continue
                    out.append({'id': 'atoi:geste:' + str(x['id']), 'cat': 'atoi', 'ts': now, 'title': 'À toi · ' + clean(x.get('geste') or x.get('titre') or 'Geste', TITLE_MAX),
                                'text': clean(x.get('duree') or '', 20), 'target': {'view': 'pdca', 'item': 'carte', 'id': str(x['id'])}})
            for d in g.get('decisions') or []:
                if not d.get('id'):
                    continue
                out.append({'id': 'atoi:dec:' + str(d['id']), 'cat': 'atoi', 'ts': now, 'title': 'À toi · ' + clean(d.get('titre') or 'Décision', TITLE_MAX),
                            'text': clean(d.get('quoi') or 'Décision attendue', TEXT_MAX), 'target': {'view': 'pdca', 'item': 'carte', 'id': str(d['id'])}})
            if g.get('erreur'):
                incomplet = True
        except Exception:
            incomplet = True
        try:
            for num, texte in self.questions() or []:
                out.append({'id': 'atoi:ask:%s:%s' % (num, _h(texte)), 'cat': 'atoi', 'ts': now, 'title': 'À toi · question de GONA',
                            'text': clean(texte, TEXT_MAX), 'target': {'view': 'pdca', 'item': 'ask', 'id': str(num)}})
        except Exception:
            incomplet = True
        return out[:MAX_ITEMS], incomplet

    def messages(self, since):
        """Réponses finales de GONA arrivées après `since` (recouvrement de 30 s, dédoublonné par le téléphone). Sans `since` (premier
        passage) : seulement la fenêtre de recouvrement, que le téléphone range dans son repère de départ sans la notifier."""
        now = self.clock()
        since = since or now
        floor = max(float(since) - OVERLAP, now - GONA_WINDOW)
        with closing(sqlite3.connect(self.db_path, timeout=10)) as c:
            c.row_factory = sqlite3.Row
            cols = {r[1] for r in c.execute('pragma table_info(submissions)')}   # `live`/`origin` n'existent pas dans toutes les versions de la base
            sel = ', '.join(('s.%s' % k) if k in cols else ("%s as %s" % (d, k)) for k, d in (('origin', "'mc'"), ('live', '0')))
            rows = c.execute(
                "select m.id, m.ts, m.text, m.source, " + sel + ", s.state from messages m "
                "left join submissions s on s.submission=m.submission "
                "where m.role='assistant' and m.ts>? order by m.id limit 60", (floor,)).fetchall()
        out = []
        for r in rows:
            text = (r['text'] or '').strip()
            if not text or SILENT_RE.match(text) or text.startswith(FAILED_PREFIX):
                continue
            if (r['source'] or '').startswith('rt:') or r['live']:
                continue          # voix directe : Thibaud entend déjà la réponse
            if r['origin'] == 'tg':
                continue          # réponse déjà livrée dans le DM Telegram
            if r['state'] in ('failed', 'cancelled', 'queued', 'running', 'steered'):
                continue          # tour échoué, interrompu ou pas fini
            out.append({'id': 'gona:%d' % r['id'], 'cat': 'gona', 'ts': r['ts'], 'title': 'GONA', 'text': clean(text, TEXT_MAX),
                        'target': {'view': 'chat'}})
        return out[-MAX_ITEMS:]

    # ---- instantané ---------------------------------------------------------------------------------------------
    def snapshot(self, user, owner, since=None):
        """owner : l'utilisateur peut voir « À toi » et le fil (propriétaire). Autre compte : aucune alerte privée."""
        now = self.clock()
        out = {'now': now, 'items': [], 'partial': [], 'cats': ['report', 'atoi', 'gona']}
        if not owner:
            out['enabled'] = False
            return out
        out['enabled'] = True
        for cat, fn in (('report', lambda: self.reports(user)), ('gona', lambda: self.messages(since))):
            try:
                out['items'].extend(fn())
            except Exception:
                out['partial'].append(cat)
        try:
            items, incomplet = self.atoi()
            out['items'].extend(items)
            if incomplet:
                out['partial'].append('atoi')
        except Exception:
            out['partial'].append('atoi')
        return out
