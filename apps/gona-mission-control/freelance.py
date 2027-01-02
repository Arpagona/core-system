"""Freelance (GONA personnelle, espace PRIVÉ de Thibaud) : le même tableau que Candidatures, pour la prospection de missions
et de clients freelance ARPAGONA.

Ce que ce module reprend de Candidatures (même moteur, `candidatures.Candidatures`) : fiches avec révision, historique, contact,
pièces (CV, brouillon mail relu dans la boîte), réponses, relances, prochaines actions, protection des modifications humaines.

Ce qui change :
- Source UNIQUE : le fichier cockpit ARPAGONA `freelance.json`, alimenté par la veille de 18 h (carte t_572bdecf) et les sprints
  commerciaux. L'onglet le relit dès qu'il change (idempotent, aucune modification humaine écrasée). Aucun lien avec le suivi emploi.
- Statuts adaptés : À qualifier, Prêt, Brouillon, Envoyé, Déposé, Réponse, Échange/RDV, Proposition, Signée, Refus/pourvue, Abandonnée.
- Champs propres : TJM, durée, télétravail, démarrage, intermédiaire, type (mission ou client).
- Base séparée (`freelance/freelance.db`, 0600), jamais mélangée avec la base Candidatures.
- Ce module n'ENVOIE JAMAIS (aucun SMTP). « Envoyé » / « Déposé » / « Signée » : preuve exigée dans la source, ou confirmation humaine.
"""
import json
import hashlib
import re
from contextlib import closing
from datetime import datetime
from pathlib import Path

import candidatures as C
from candidatures import CandError, TZ, canon_url, clean, day_ts, now

STATUTS = ('a_etudier', 'pret', 'brouillon', 'depose', 'envoye', 'reponse', 'entretien', 'proposition', 'signe', 'refus', 'abandon')
LIBELLES = {'a_etudier': 'À qualifier', 'pret': 'Dossier prêt, non envoyé', 'brouillon': 'Brouillon mail (non envoyé)',
            'depose': 'Déposé sur la plateforme (confirmé)', 'envoye': 'Mail envoyé (confirmé)', 'reponse': 'Réponse reçue',
            'entretien': 'Échange / RDV planifié', 'proposition': 'Proposition en cours', 'signe': 'Mission signée',
            'refus': 'Refus ou mission pourvue', 'abandon': 'Abandonnée'}
EN_COURS = ('depose', 'envoye', 'reponse', 'entretien', 'proposition')
ACTIONS = {'envoi_confirme': 'envoye', 'depot_confirme': 'depose', 'reponse': 'reponse', 'entretien': 'entretien', 'proposition': 'proposition',
           'signe': 'signe', 'refus': 'refus', 'abandon': 'abandon', 'reouvrir': 'pret'}
TYPES = ('mission', 'client')
TELETRAVAIL = ('remote', 'hybride', 'sur site')
EXTRA = ('tjm', 'duree', 'teletravail', 'demarrage', 'intermediaire')
EDITABLES = C.EDITABLES + EXTRA + ('flux',)
IMPORTES = ('entreprise', 'poste', 'ville', 'contrat', 'lien', 'ref', 'canal', 'adequation', 'notes_import', 'prochaine_action', 'prochaine_date',
            'date_publication', 'verifie_le', 'dossier_rel', 'lettre', 'cv_key', 'flux') + EXTRA
DATES_ETAT = ('envoye_le', 'depose_le', 'reponse_le', 'entretien_le', 'relance_prevue_le')
PREUVE_REQUISE = ('envoye', 'depose', 'signe')
DOSSIER_RACINES = ('reports', 'cockpit', 'documents')
FEED_VERSION = 1


def cle_piste(pid):
    return hashlib.sha1(('freelance|' + str(pid)).encode()).hexdigest()[:16]


def _ts(v):
    try:
        return day_ts(v)
    except CandError:
        return 'invalide'


VEILLE_STATUTS = {'detectee': 'a_etudier', 'a_etudier': 'a_etudier', 'dossier_pret': 'pret', 'a_modifier': 'pret', 'propose': 'pret', 'valide': 'pret',
                  'a_deposer': 'pret', 'envoi_en_cours': 'pret', 'envoye_non_verifie': 'pret', 'envoye': 'envoye', 'refuse': 'abandon', 'ecartee': 'abandon'}


def _lire_json(path, requis=True):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except FileNotFoundError:
        if requis:
            raise CandError('Source Freelance absente', 503)
        return None
    except (OSError, ValueError) as e:
        raise CandError('Source Freelance illisible (%s : %s)' % (Path(path).name, type(e).__name__), 503)


def _jour(ts):
    """'2026-12-14T19:10:00+01:00' -> '2026-12-14 19:10' (heure de Paris déjà dans la source)."""
    m = re.match(r'^(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2}))?', ts or '')
    return None if not m else (m.group(1) + (' ' + m.group(2) if m.group(2) else ''))


def depuis_veille(o):
    """Offre du pipeline veille 18 h (freelance-pipeline-v1) -> piste normalisable. Statut « envoyé » SEULEMENT avec Message-ID vérifié dans Envoyés."""
    envoi = o.get('envoi') or {}
    st = VEILLE_STATUTS.get(o.get('statut'), 'a_etudier')
    preuve = None
    if st == 'envoye':
        if envoi.get('message_id') and envoi.get('verifie_dans_envoyes'):
            preuve = 'Message-ID %s vérifié dans Envoyés (%s)' % (envoi['message_id'], envoi.get('boite') or 'boîte ARPAGONA')
        else:
            st = 'pret'
    lien = o.get('lien') or ''
    tjm = None
    if o.get('tjm_min'):
        tjm = '%s%s €/j HT' % (o['tjm_min'], '–%s' % o['tjm_max'] if o.get('tjm_max') else '')
    rel = o.get('relance') or {}
    notes = [o.get('notes')] + (['Écartée : ' + '; '.join(o['raisons'])] if o.get('raisons') else []) + ([] if re.match(r'^https?://', lien) or not lien else ['Référence : ' + lien])
    lieu = o.get('lieu') or ''
    tt = 'remote' if re.search(r'remote', lieu, re.I) else 'hybride' if re.search(r'hybride', lieu, re.I) else None
    return {'id': o['id'], 'entreprise': o.get('entreprise'), 'poste': o.get('poste'), 'type': 'mission', 'ville': lieu if lieu and lieu != '?' else None, 'teletravail': tt,
            'tjm': ('estimé ' + tjm if o.get('estime') else tjm), 'lien': lien if re.match(r'^https?://', lien) else None, 'canal': {'mail': 'mail', 'portail': 'portail'}.get(o.get('canal')),
            'statut': st, 'preuve': preuve, 'adequation': o.get('adequation'), 'date_publication': o.get('date_publication'), 'verifie_le': o.get('premiere_vue'),
            'contact_email': envoi.get('to'), 'envoye_le': _jour(envoi.get('ts')) if st == 'envoye' else None,
            'relance_prevue_le': _jour(rel.get('date')) if rel.get('statut', 'a_faire') == 'a_faire' and st == 'envoye' else None,
            'notes': ' '.join(n for n in notes if n), 'historique': [{'date': _jour(h.get('ts')), 'texte': ('%s — %s' % (h.get('statut'), h.get('note'))) if h.get('note') else h.get('statut')} for h in o.get('historique') or [] if isinstance(h, dict)],
            'dossier_rel': o.get('dossier') if str(o.get('dossier') or '').endswith('.md') else None}


def charger_source(path):
    """Source = dossier cockpit/freelance/ : pipeline.json (veille 18 h, lu tel quel) + pistes.json (prospects et enrichissements par id).
    Un fichier unique au format pistes.json est aussi accepté (tests). Retourne un dict {schema_version, pistes}."""
    path = Path(path)
    if path.is_file():
        return _lire_json(path)
    pipe = _lire_json(path / 'pipeline.json', requis=False)
    plus = _lire_json(path / 'pistes.json', requis=False)
    if pipe is None and plus is None:
        raise CandError('Source Freelance absente (pipeline.json / pistes.json)', 503)
    if pipe is not None and (not isinstance(pipe, dict) or not isinstance(pipe.get('offres'), list)):
        raise CandError('pipeline.json : liste « offres » attendue', 503)
    par_id, ordre = {}, []
    for o in (pipe or {}).get('offres', []):
        if isinstance(o, dict) and o.get('id') and o.get('entreprise') and o.get('poste'):
            par_id[o['id']] = depuis_veille(o); ordre.append(o['id'])
    for q in (plus or {}).get('pistes', []):
        if not isinstance(q, dict) or not q.get('id'):
            continue
        base = par_id.get(q['id'])
        if base is None:
            par_id[q['id']] = dict(q); ordre.append(q['id'])
        else:   # la veille garde statut, preuve et dates d'envoi ; les enrichissements remplissent le reste
            for k, v in q.items():
                if k in ('statut', 'preuve', 'envoye_le', 'depose_le') or v in (None, ''):
                    continue
                if k == 'historique':
                    base['historique'] = (base.get('historique') or []) + v
                elif base.get(k) in (None, '') or k in ('lettre', 'dossier_rel', 'prochaine_action', 'prochaine_date', 'contact_nom'):
                    base[k] = v
    return {'schema_version': FEED_VERSION, 'pistes': [par_id[i] for i in ordre]}


def lire_feed(path):
    """Lit et valide la source. Retourne (pistes normalisées, problèmes). Une piste invalide est écartée, jamais devinée."""
    problems, out = [], []
    data = charger_source(path)
    if not isinstance(data, dict) or data.get('schema_version') != FEED_VERSION or not isinstance(data.get('pistes'), list):
        raise CandError('Source Freelance : schema_version %d et liste « pistes » attendus' % FEED_VERSION, 503)
    ids, liens = set(), {}
    for i, p in enumerate(data['pistes']):
        if not isinstance(p, dict):
            problems.append('piste %d : objet attendu' % i); continue
        pid = clean(p.get('id'), 120)
        ent, poste = clean(p.get('entreprise'), 200), clean(p.get('poste'), 300)
        if not pid or not ent or not poste:
            problems.append('piste %d : id, entreprise et poste requis' % i); continue
        if pid in ids:
            problems.append('%s : id en double, ignorée' % pid); continue
        ids.add(pid)
        lien = clean(p.get('lien'), 1000)
        if lien and not re.match(r'^https?://', lien):
            problems.append('%s : lien http(s) requis, lien ignoré' % pid); lien = None
        if lien and canon_url(lien) in liens:
            problems.append('%s : même lien que %s (doublon), ignorée' % (pid, liens[canon_url(lien)])); continue
        if lien:
            liens[canon_url(lien)] = pid
        statut = p.get('statut') or 'a_etudier'
        if statut not in STATUTS:
            problems.append('%s : statut « %s » inconnu, ramené à « À qualifier »' % (pid, statut)); statut = 'a_etudier'
        preuve = clean(p.get('preuve'), 500)
        if statut in PREUVE_REQUISE and not preuve:
            problems.append('%s : statut « %s » sans preuve, ramené à « prêt »' % (pid, statut)); statut = 'pret'
        mail = clean(p.get('contact_email'), 200)
        if mail and not C.ADDRESS.match(mail):
            problems.append('%s : adresse invalide, ignorée' % pid); mail = None
        row = {'id': pid, 'cle': cle_piste(pid), 'entreprise': ent, 'poste': poste, 'lien': lien, 'statut': statut, 'preuve': preuve,
               'contact_nom': clean(p.get('contact_nom'), 200), 'contact_email': mail}
        flux = p.get('type') or p.get('flux')
        row['flux'] = flux if flux in TYPES else None
        if flux and flux not in TYPES:
            problems.append('%s : type « %s » inconnu' % (pid, flux))
        tt = clean(p.get('teletravail'), 40)
        row['teletravail'] = tt.lower() if tt else None
        row['canal'] = p.get('canal') if p.get('canal') in C.CANAUX else ('portail' if lien else 'inconnu')
        try:
            adq = int(p['adequation']) if p.get('adequation') not in (None, '') else None
            row['adequation'] = adq if adq is None or 1 <= adq <= 5 else None
        except (TypeError, ValueError):
            row['adequation'] = None
        for k in ('ville', 'contrat', 'ref', 'tjm', 'duree', 'demarrage', 'intermediaire', 'date_publication', 'verifie_le', 'prochaine_action', 'dossier_rel'):
            row[k] = clean(p.get(k), 500)
        row['notes_import'] = clean(p.get('notes'), 4000)
        row['lettre'] = clean(p.get('lettre'), C.TEXT_MAX)
        row['cv'] = clean(p.get('cv'), 200)
        for k in DATES_ETAT + ('prochaine_date',):
            v = _ts(p.get(k))
            if v == 'invalide':
                problems.append('%s : date « %s » invalide pour %s, ignorée' % (pid, p.get(k), k)); v = None
            row[k] = v
        hist = []
        for h in p.get('historique') or []:
            t, txt = _ts(h.get('date')) if isinstance(h, dict) else None, clean(h.get('texte'), 1500) if isinstance(h, dict) else None
            if t and t != 'invalide' and txt:
                hist.append((t, txt))
        row['historique'] = hist
        out.append(row)
    return out, problems


class Freelance(C.Candidatures):
    DIRNAME, DBNAME = 'freelance', 'freelance.db'
    STATUTS, LIBELLES, EN_COURS = STATUTS, LIBELLES, EN_COURS
    EDITABLES, IMPORTES = EDITABLES, IMPORTES
    EXTRA_COLS = EXTRA
    ACTIONS = ACTIONS
    CONFIRMEES = ('envoi_confirme', 'depot_confirme', 'signe')
    FINAUX = ('refus', 'abandon', 'signe')
    REPONDUS = ('reponse', 'entretien', 'proposition')
    CV_REQUIS = False
    NOUN = 'Piste'
    TXT_ENTRETIEN = 'Échange ou rendez-vous prévu le %s.'
    TXT_ETAT = {'refus': 'Refus reçu, ou mission pourvue.', 'abandon': 'Piste abandonnée.', 'proposition': 'Proposition ou devis en cours.',
                'signe': 'Mission SIGNÉE (confirmé par Thibaud).'}
    TXT_CREATION = 'Piste créée à la main dans l\'onglet (hors cockpit : à reporter dans la source si elle doit y vivre).'

    def __init__(self, data_dir, feed=None, docs_root=None, cv_dir=None, **kw):
        self.feed = Path(feed) if feed else None
        self.docs_root = Path(docs_root) if docs_root else None
        super().__init__(data_dir, source_dir=cv_dir, **kw)

    # -- source cockpit
    def _source_sig(self):
        if not self.feed or not self.feed.exists():
            return None
        fichiers = [self.feed] if self.feed.is_file() else [self.feed / n for n in ('pipeline.json', 'pistes.json')]
        return '|'.join('%d:%d' % (f.stat().st_mtime_ns, f.stat().st_size) for f in fichiers if f.is_file())

    def sync_source(self):
        """Relit la source dès qu'elle a changé. Une source illisible n'écrase rien : l'erreur est montrée dans l'onglet."""
        sig = self._source_sig()
        if sig is None:
            return None
        with closing(self._db()) as db:
            r = db.execute("select v from meta where k='source_sig'").fetchone()
        if r and r['v'] == sig:
            return None
        try:
            return self.importer(acteur='sync')
        except Exception as e:
            msg = e.args[0] if isinstance(e, CandError) and e.args else type(e).__name__
            with closing(self._db()) as db:
                self._meta_set(db, 'feed_problemes', json.dumps(['Lecture impossible, données précédentes conservées : %s' % msg], ensure_ascii=False))
                db.commit()
            return None

    def liste(self):
        out = super().liste()
        out['source'] = {'configuree': bool(self.feed and self.feed.exists()), 'nom': 'cockpit ARPAGONA (freelance/)'}
        with closing(self._db()) as db:
            r = db.execute("select v from meta where k='feed_maj'").fetchone()
            p = db.execute("select v from meta where k='feed_problemes'").fetchone()
        out['source']['maj'] = float(r['v']) if r and r['v'] else None
        out['source']['problemes'] = json.loads(p['v']) if p and p['v'] else []
        out['types'] = [{'id': 'mission', 'libelle': 'Missions'}, {'id': 'client', 'libelle': 'Clients ciblés'}]
        return out

    def _cv_par_nom(self, nom):
        for k, (p, _) in self.cv_liste().items():
            if p.name == nom:
                return k
        return None

    def importer(self, source_rows=None, acteur='import'):
        depuis_source = source_rows is None
        problemes = []
        if source_rows is None:
            if not (self.feed and self.feed.exists()):
                raise CandError('Source cockpit Freelance non configurée', 503)
            source_rows, problemes = lire_feed(self.feed)
        with self.lock:
            sauv = self.backup('avant-import')
            cr = maj = inchanges = 0
            with closing(self._db()) as db:
                existants = [dict(r) for r in db.execute('select * from dossiers')]
                for s in source_rows:
                    r = next((x for x in existants if x['cle'] == s['cle']), None)
                    if r is None and s.get('lien'):
                        r = next((x for x in existants if x['lien'] and canon_url(x['lien']) == canon_url(s['lien'])), None)   # adopte une piste créée à la main
                    s['cv_key'] = self._cv_par_nom(s['cv']) if s.get('cv') else None
                    if r is None:
                        cols = ['cle', 'source', 'statut', 'cree', 'maj'] + list(self.IMPORTES) + list(DATES_ETAT)
                        vals = [s['cle'], 'cockpit', s['statut'], now(), now()] + [s.get(c) for c in self.IMPORTES] + [s.get(c) for c in DATES_ETAT]
                        cur = db.execute('insert into dossiers(%s) values(%s)' % (','.join(cols), ','.join('?' * len(cols))), vals)
                        did = cur.lastrowid
                        self._hist(db, did, 'import', 'Piste importée du cockpit ARPAGONA (%s). Rien n\'est envoyé.' % self.LIBELLES.get(s['statut']), acteur)
                        if s['statut'] in PREUVE_REQUISE:
                            self._hist(db, did, 'statut', '%s — preuve notée dans la source : %s' % (self.LIBELLES.get(s['statut']), s['preuve']), acteur)
                        self._hist_source(db, did, s)
                        existants.append(dict(zip(cols, vals), id=did, edites='[]'))
                        cr += 1
                        continue
                    edites = set(json.loads(r['edites']))
                    sets, changed = {}, []
                    for c in self.IMPORTES:
                        if c != 'notes_import' and c in edites:
                            continue
                        new = s.get(c)
                        if new is None or new == r.get(c):
                            continue
                        sets[c] = new; changed.append(c)
                    for c in DATES_ETAT:
                        if c in edites or (c in ('envoye_le', 'depose_le') and 'statut' in edites):
                            continue
                        if s.get(c) is not None and s[c] != r.get(c):
                            sets[c] = s[c]; changed.append(c)
                    txt_etat = None
                    if 'statut' not in edites and s['statut'] != r['statut']:
                        sets['statut'] = s['statut']
                        txt_etat = 'Statut mis à jour par la source : %s → %s%s' % (self.LIBELLES.get(r['statut']), self.LIBELLES.get(s['statut']),
                                                                                    ' (preuve : %s)' % s['preuve'] if s['statut'] in PREUVE_REQUISE else '')
                    if sets:
                        db.execute('update dossiers set %s, maj=?, rev=rev+1 where id=?' % ','.join(k + '=?' for k in sets), list(sets.values()) + [now(), r['id']])
                        if changed:
                            self._hist(db, r['id'], 'import', 'Source mise à jour : %s. Modifications humaines conservées.' % ', '.join(changed), acteur)
                        if txt_etat:
                            self._hist(db, r['id'], 'statut', txt_etat, acteur)
                    nouveaux = self._hist_source(db, r['id'], s)
                    if sets or nouveaux:
                        maj += 1
                    else:
                        inchanges += 1
                if depuis_source:
                    self._meta_set(db, 'source_sig', self._source_sig() or '')
                    self._meta_set(db, 'feed_maj', str(now()))
                    self._meta_set(db, 'feed_problemes', json.dumps(problemes, ensure_ascii=False))
                db.commit()
        return {'crees': cr, 'mis_a_jour': maj, 'inchanges': inchanges, 'sauvegarde': sauv, 'total_source': len(source_rows), 'problemes': problemes}

    def _hist_source(self, db, did, s):
        """Historique daté fourni par la source : ajouté une seule fois (même instant et même texte = déjà là)."""
        n = 0
        for ts, txt in s.get('historique') or []:
            if not db.execute('select 1 from historique where dossier_id=? and ts=? and texte=?', (did, ts, txt[:1500])).fetchone():
                db.execute('insert into historique(dossier_id, ts, genre, texte, acteur) values(?,?,?,?,?)', (did, ts, 'source', txt[:1500], 'veille'))
                n += 1
        return n

    # -- édition
    def _creer_extra(self, db, did, b):
        sets = {k: clean(b.get(k), 200) for k in EXTRA if b.get(k)}
        if b.get('flux') in TYPES:
            sets['flux'] = b['flux']
        if sets:
            db.execute('update dossiers set %s where id=?' % ','.join(k + '=?' for k in sets), list(sets.values()) + [did])

    def modifier(self, did, rev, champs):
        if isinstance(champs, dict):
            if champs.get('flux') not in (None, '') and champs['flux'] not in TYPES:
                raise CandError('Type inconnu (mission ou client)')
            if champs.get('teletravail') not in (None, '') and str(champs['teletravail']).strip().lower() not in TELETRAVAIL:
                raise CandError('Télétravail : remote, hybride ou sur site')
            if champs.get('teletravail'):
                champs = dict(champs, teletravail=str(champs['teletravail']).strip().lower())
        return super().modifier(did, rev, champs)

    # -- textes (jamais envoyés)
    def _defauts(self, d, genre):
        if genre == 'relance':
            return self._texte_relance(dict(d))
        return {'objet': 'Mission — %s%s' % (d['poste'], ' (réf. %s)' % d['ref'] if d['ref'] else ''), 'corps': (d['lettre'] or '').strip()}

    def _texte_relance(self, d):
        envoi = d.get('envoye_le') or d.get('depose_le')
        quand = datetime.fromtimestamp(envoi, TZ).strftime('%d/%m/%Y') if envoi else None
        via = 'par mail' if d.get('envoye_le') else 'via votre plateforme'
        salut = 'Bonjour %s,' % d['contact_nom'] if d.get('contact_nom') else 'Bonjour,'
        corps = ('%s\n\nJe me permets de revenir vers vous au sujet de ma proposition pour « %s »%s, transmise %s%s.\n\n'
                 'Elle reste d\'actualité pour moi. Je peux répondre à vos questions lors d\'un échange court, à votre convenance.\n\n'
                 'Dans l\'attente de votre retour, je vous souhaite une bonne journée.\n\nCordialement%s') % (
            salut, d['poste'], ' (réf. %s)' % d['ref'] if d.get('ref') else '', via, ' le %s' % quand if quand else '',
            ',\n' + self.signature if self.signature else '')
        return {'objet': 'Relance — %s%s' % (d['poste'], ' (réf. %s)' % d['ref'] if d.get('ref') else ''), 'corps': corps}

    # -- dossier local (rapport) : lisible depuis l'onglet, y compris sur mobile
    def dossier_chemin(self, did):
        with closing(self._db()) as db:
            r = db.execute('select dossier_rel from dossiers where id=?', (did,)).fetchone()
        if not r or not r['dossier_rel'] or not self.docs_root:
            raise CandError('Aucun dossier local pour cette piste', 404)
        rel = Path(r['dossier_rel'])
        p = (self.docs_root / rel).resolve()
        racine = self.docs_root.resolve()
        if rel.is_absolute() or not rel.parts or racine not in p.parents or p.relative_to(racine).parts[0] not in DOSSIER_RACINES \
                or p.suffix != '.md' or not p.is_file():
            raise CandError('Dossier local introuvable', 404)
        return p

    def dossier_texte(self, did):
        p = self.dossier_chemin(did)
        texte = p.read_text(encoding='utf-8', errors='replace')
        return {'nom': p.name, 'texte': texte[:C.TEXT_MAX], 'tronque': len(texte) > C.TEXT_MAX}
