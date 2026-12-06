"""Pilotage stratégique (module personnel par compte) : un seul fichier d'état, des points sur résultats, des cases du jour.

Règles (contrat du 02/12/2026, essai jusqu'au 10/01/2027) :
- Les points récompensent UNIQUEMENT des résultats : message envoyé, appel tenu, devis envoyé, jour facturé,
  euros encaissés, repos réel. Jamais le temps passé. Une action sans résultat (type « travail ») vaut 0 point.
- Au plus 3 actions par jour, dont au moins 1 contact humain réel.
- Cocher écrit dans le fichier (journal des points en ajout seul, total = somme du journal).
  Décocher retire exactement les points accordés. Une case du futur ne se coche pas.
- Série de jours (Cap, 05/12/2026) : un jour compte s'il porte au moins une coche (repos réel compris, travail à 0 point
  compris). Un jour manqué est pardonné une fois par semaine ISO (jour de grâce). Aucune pénalité, aucun point retiré :
  une série interrompue repart simplement de zéro. Calcul 100 % dérivé du journal (aucune clé obligatoire en plus).
- La coche est déclarative : la revue du lundi la compare aux faits (mails envoyés, factures) et corrige par une
  écriture « correction » si besoin. Rien d'ici n'envoie quoi que ce soit.

Fichier d'état : un par compte, sous le dossier de données du compte (perso.py). Absent = créé vide à la première ouverture. Bibliothèque standard seulement.
"""
import contextlib
import fcntl
import json
import os
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo('Europe/Paris')
KINDS = ('message_envoye', 'appel_tenu', 'devis_envoye', 'jour_facture', 'euro_encaisse', 'repos_reel')
TYPES = ('contact', 'travail', 'repos')
MAX_PAR_JOUR = 3
DEFAULT_BAREME = {'message_envoye': 10, 'appel_tenu': 30, 'devis_envoye': 50, 'jour_facture': 100,
                  'euro_encaisse_par_10': 1, 'repos_reel': 15, 'repos_max_par_semaine': 2}
DEFAULT_NIVEAUX = [{'niveau': 1, 'nom': 'Amorçage', 'seuil': 0}, {'niveau': 2, 'nom': 'Terrain', 'seuil': 150},
                   {'niveau': 3, 'nom': 'Traction', 'seuil': 400}, {'niveau': 4, 'nom': 'Revenu', 'seuil': 900},
                   {'niveau': 5, 'nom': 'Indépendant', 'seuil': 2000}]


SERIE_RECOMPENSE = 7   # animation sobre à chaque multiple de 7 jours de série


def jours_actifs(state, today=None):
    """Dates (ISO) où au moins une case est cochée et non annulée ; les dates futures sont ignorées."""
    out = set()
    for h in state.get('historique', []):
        if h.get('type') == 'coche' and not h.get('annulee') and h.get('date'):
            try:
                d = date.fromisoformat(h['date'])
            except ValueError:
                continue
            if today is None or d <= today:
                out.add(d)
    return out


def serie(state, today):
    """Série en cours au jour `today` : {jours, meilleure, aujourdhui_fait, grace_utilisee, statut}.

    On part d'aujourd'hui (ou d'hier si la journée n'est pas encore cochée), on remonte jour par jour. Un jour sans coche
    est pardonné s'il est le premier de sa semaine ISO ; le deuxième jour manqué de la même semaine arrête la série."""
    actifs = jours_actifs(state, today)
    if not actifs:
        return {'jours': 0, 'meilleure': 0, 'aujourdhui_fait': False, 'grace_utilisee': False, 'statut': 'a_commencer'}

    def _jours(fin):
        d = fin if fin in actifs else fin - timedelta(days=1)
        premier, n, graces = min(actifs), 0, set()
        while d >= premier:
            if d in actifs:
                n += 1
            else:
                wk = _semaine(d)
                if wk in graces:
                    break
                graces.add(wk)
            d -= timedelta(days=1)
        return n, graces

    n, graces = _jours(today)
    meilleure = max([n] + [_jours(d)[0] for d in actifs])
    fait = today in actifs
    return {'jours': n, 'meilleure': meilleure, 'aujourdhui_fait': fait, 'grace_utilisee': _semaine(today) in graces,
            'statut': 'fait' if fait else ('a_poursuivre' if n else 'a_commencer')}


class PilotageError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _now():
    return datetime.now(TZ)


def _semaine(d):
    iso = d.isocalendar()
    return (iso[0], iso[1])


def valider(state):
    """Liste d'erreurs de contrat ; vide = état conforme."""
    errs, par_jour, ids = [], {}, set()
    for a in state.get('actions', []):
        for k in ('id', 'date', 'titre', 'type'):
            if not a.get(k):
                errs.append('action sans %s : %s' % (k, a.get('id', '?')))
        if a.get('id') in ids:
            errs.append('id en double : %s' % a.get('id'))
        ids.add(a.get('id'))
        if a.get('type') not in TYPES:
            errs.append('type inconnu : %s' % a.get('id'))
        if a.get('resultat') not in (None,) + KINDS:
            errs.append('résultat inconnu : %s' % a.get('id'))
        if a.get('type') == 'travail' and a.get('resultat'):
            errs.append('une action de travail ne rapporte jamais de points : %s' % a.get('id'))
        par_jour.setdefault(a.get('date'), []).append(a)
    for jour, acts in sorted(par_jour.items()):
        if len(acts) > MAX_PAR_JOUR:
            errs.append('%s : %d actions (max %d)' % (jour, len(acts), MAX_PAR_JOUR))
        jour_de_repos = all(a.get('type') == 'repos' for a in acts)   # un jour 100 % repos n'exige pas de contact
        if not jour_de_repos and not any(a.get('type') == 'contact' for a in acts):
            errs.append('%s : aucun contact humain réel' % jour)
    return errs


class Pilotage:
    def __init__(self, path):
        self.path = Path(path)

    @property
    def enabled(self):
        return self.path.is_file()

    @contextlib.contextmanager
    def _lock(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(str(self.path) + '.lock', 'w') as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lk, fcntl.LOCK_UN)

    def load(self):
        try:
            return json.loads(self.path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            raise PilotageError('Pilotage non configuré sur cette installation', 404)
        except ValueError:
            raise PilotageError('Fichier de pilotage illisible', 500)

    def _save(self, state, now):
        state['maj'] = now.isoformat(timespec='seconds')
        fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), prefix='.state-', suffix='.tmp')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump(state, f, ensure_ascii=False, indent=1)
                f.write('\n')
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(tmp)

    # ---- points -------------------------------------------------------------------------------------------
    @staticmethod
    def total(state):
        return sum(int(h.get('points', 0)) for h in state.get('historique', []))

    @staticmethod
    def points_semaine(state, today):
        wk = _semaine(today)
        return sum(int(h.get('points', 0)) for h in state.get('historique', [])
                   if h.get('date') and _semaine(date.fromisoformat(h['date'])) == wk)

    @staticmethod
    def niveau(state, total):
        niveaux = sorted(state.get('niveaux') or DEFAULT_NIVEAUX, key=lambda n: n['seuil'])
        cur = max((n for n in niveaux if total >= n['seuil']), key=lambda n: n['seuil'], default=niveaux[0])
        nxt = next((n for n in niveaux if n['seuil'] > total), None)
        return {'niveau': cur['niveau'], 'nom': cur['nom'], 'seuil': cur['seuil'],
                'suivant': ({'nom': nxt['nom'], 'seuil': nxt['seuil'], 'reste': nxt['seuil'] - total} if nxt else None)}

    def _barème(self, state):
        b = dict(DEFAULT_BAREME)
        b.update(state.get('bareme') or {})
        return b

    def _points_action(self, state, action, jour):
        if not action.get('resultat'):
            return 0
        b = self._barème(state)
        pts = int(b.get(action['resultat'], 0))
        if action['resultat'] == 'repos_reel':
            wk = _semaine(jour)
            deja = sum(1 for h in state.get('historique', []) if h.get('type') == 'coche' and h.get('resultat') == 'repos_reel'
                       and h.get('date') and _semaine(date.fromisoformat(h['date'])) == wk and not h.get('annulee'))
            if deja >= int(b['repos_max_par_semaine']):
                return 0
        return pts

    # ---- lecture ------------------------------------------------------------------------------------------
    def snapshot(self, now=None):
        now = now or _now()
        today = now.date()
        s = self.load()
        total = self.total(s)
        du_jour = [a for a in s.get('actions', []) if a.get('date') == today.isoformat()]
        prochaines = [a for a in s.get('actions', []) if today.isoformat() < a.get('date', '') <= date.fromordinal(today.toordinal() + 3).isoformat()]
        retard = [a for a in s.get('actions', []) if a.get('date', '') < today.isoformat() and not a.get('fait') and a.get('resultat')]
        s['calcul'] = {'aujourdhui': today.isoformat(), 'total': total, 'semaine': self.points_semaine(s, today),
                       'niveau': self.niveau(s, total), 'serie': serie(s, today), 'actions_du_jour': du_jour, 'prochaines': prochaines,
                       'en_retard': retard, 'erreurs_contrat': valider(s)}
        return s

    # ---- écriture -----------------------------------------------------------------------------------------
    def cocher(self, action_id, fait=True, now=None):
        now = now or _now()
        today = now.date()
        if not isinstance(action_id, str) or not isinstance(fait, bool):
            raise PilotageError('Requête invalide')
        with self._lock():
            s = self.load()
            a = next((x for x in s.get('actions', []) if x.get('id') == action_id), None)
            if a is None:
                raise PilotageError('Action inconnue', 404)
            jour = date.fromisoformat(a['date'])
            if jour > today:
                raise PilotageError('Cette action n\'est pas encore à faire : on ne coche pas le futur', 409)
            if bool(a.get('fait')) == fait:
                return self._result(s, a, 0, today)
            hist = s.setdefault('historique', [])
            avant = (serie(s, today)['jours'], self.niveau(s, self.total(s))['niveau'])
            if fait:
                pts = self._points_action(s, a, jour)
                a.update(fait=True, fait_le=now.isoformat(timespec='seconds'), points_accordes=pts)
                hist.append({'ts': now.isoformat(timespec='seconds'), 'date': today.isoformat(), 'type': 'coche', 'action': a['id'],
                             'resultat': a.get('resultat'), 'label': a['titre'], 'points': pts})
            else:
                pts = -int(a.get('points_accordes', 0))
                for h in reversed(hist):
                    if h.get('type') == 'coche' and h.get('action') == a['id'] and not h.get('annulee'):
                        h['annulee'] = True
                        break
                a.update(fait=False, fait_le=None, points_accordes=0)
                hist.append({'ts': now.isoformat(timespec='seconds'), 'date': today.isoformat(), 'type': 'decoche', 'action': a['id'],
                             'resultat': a.get('resultat'), 'label': a['titre'], 'points': pts})
            self._save(s, now)
            return self._result(s, a, pts, today, avant if fait else None)

    def _result(self, s, a, pts, today, avant=None):
        total = self.total(s)
        r = {'ok': True, 'action': a, 'points': pts, 'total': total, 'semaine': self.points_semaine(s, today),
             'niveau': self.niveau(s, total), 'serie': serie(s, today)}
        r['recompense'] = self._recompense(avant, r) if avant else None
        return r

    @staticmethod
    def _recompense(avant, r):
        """Passage de niveau ou multiple de 7 jours de série atteint par CETTE coche ; None sinon (jamais de son, jamais de pénalité)."""
        jours0, niveau0 = avant
        out = {}
        if r['niveau']['niveau'] > niveau0:
            out['niveau'] = {'niveau': r['niveau']['niveau'], 'nom': r['niveau']['nom']}
        j = r['serie']['jours']
        if j > jours0 and j % SERIE_RECOMPENSE == 0:
            out['serie'] = j
        return out or None

    # ---- amorçage et saisie (Atlas) -----------------------------------------------------------------------
    @staticmethod
    def etat_vide(now=None):
        now = now or _now()
        lundi = now.date() - timedelta(days=now.date().weekday())
        return {'version': 1, 'vision': {'horizon': 'à définir', 'texte': 'Aucune vision saisie pour ce compte.', 'paliers': []},
                'objectifs': {}, 'semaine': {'debut': lundi.isoformat(), 'missions': []}, 'bilans': [],
                'prochaine_revue': (lundi + timedelta(days=7)).isoformat(), 'echeances': [], 'opportunites': [],
                'essai': {'fin': (lundi + timedelta(days=90)).isoformat(), 'contrat': 'Essai à définir.'}, 'document': 'aucun',
                'actions': [], 'historique': [], 'bareme': dict(DEFAULT_BAREME), 'niveaux': [dict(n) for n in DEFAULT_NIVEAUX]}

    def initialiser(self, now=None):
        """Crée l'état vide du compte s'il n'existe pas encore. Rend True si le fichier vient d'être créé."""
        with self._lock():
            if self.path.is_file():
                return False
            self._save(self.etat_vide(now), now or _now())
            return True

    def ecrire(self, state, now=None):
        """Import volontaire d'un état complet : contrat vérifié, puis écrit d'un bloc."""
        if not isinstance(state, dict) or not isinstance(state.get('historique', []), list) or not isinstance(state.get('actions', []), list):
            raise PilotageError('État invalide : objet avec « actions » et « historique » en listes', 422)
        errs = valider(state)
        if errs:
            raise PilotageError('Contrat non respecté : ' + ' ; '.join(errs[:5]), 422)
        merged = dict(self.etat_vide(now), **state)
        with self._lock():
            self._save(merged, now or _now())
        return {'ok': True, 'actions': len(merged['actions'])}

    def ajouter_action(self, titre, jour, type_, resultat=None, pourquoi='', now=None):
        now = now or _now()
        titre = str(titre or '').strip()[:200]
        if not titre:
            raise PilotageError('Titre obligatoire', 422)
        try:
            date.fromisoformat(str(jour))
        except ValueError:
            raise PilotageError('Date : AAAA-MM-JJ', 422)
        if type_ not in TYPES:
            raise PilotageError('Type inconnu', 422)
        if resultat in ('', None):
            resultat = None
        elif resultat not in KINDS:
            raise PilotageError('Résultat inconnu', 422)
        with self._lock():
            s = self.load()
            ids = {a.get('id') for a in s.get('actions', [])}
            n = 1
            while 'a%d' % n in ids:
                n += 1
            a = {'id': 'a%d' % n, 'date': str(jour), 'titre': titre, 'type': type_, 'resultat': resultat if type_ != 'travail' else None,
                 'pourquoi': str(pourquoi or '').strip()[:300], 'fait': False}
            s.setdefault('actions', []).append(a)
            errs = valider(s)
            if errs:
                raise PilotageError('Ajout refusé : ' + ' ; '.join(errs[:3]), 409)
            self._save(s, now)
            return {'ok': True, 'action': a}

    def resultat(self, kind, label, quantite=1, now=None):
        """Résultat constaté lors d'une revue (jour facturé, € encaissés…) ; quantite = jours ou euros."""
        now = now or _now()
        if kind not in ('jour_facture', 'euro_encaisse', 'devis_envoye', 'message_envoye', 'appel_tenu', 'correction'):
            raise PilotageError('Type de résultat inconnu')
        with self._lock():
            s = self.load()
            b = self._barème(s)
            if kind == 'correction':
                pts = int(quantite)
            elif kind == 'euro_encaisse':
                pts = int(float(quantite) // 10) * int(b['euro_encaisse_par_10'])
            else:
                pts = int(b[kind]) * int(quantite)
            s.setdefault('historique', []).append({'ts': now.isoformat(timespec='seconds'), 'date': now.date().isoformat(),
                                                   'type': 'correction' if kind == 'correction' else 'resultat', 'action': None,
                                                   'resultat': None if kind == 'correction' else kind, 'label': label, 'points': pts})
            self._save(s, now)
            return self._result(s, {}, pts, now.date())

