"""Deux PDCA (LAB3D, ARPAGONA) : une seule question, « quelle est la tâche suivante ? », avec une urgence rouge/orange/vert.

Principes (demande de Thibaud, 03/12/2026) :
- Les cartes Kanban restent la source de vérité (titre, statut, tenant, lien). Le fichier de configuration ne garde que
  ce que les cartes ne portent pas : l'objectif chiffré (Plan), l'ordre des prochaines actions, les indicateurs relevés
  à la main (Check) et les ajustements décidés (Act). Aucune carte n'est recopiée.
- Une action peut renvoyer à une action de Pilotage (`pilotage`) : son titre et sa date viennent alors de l'état de
  Pilotage, et elle disparaît de la file dès qu'elle est cochée. Sans lien, elle disparaît quand sa carte est terminée.
- Cloisonnement : une carte n'apparaît que dans le domaine de son tenant. Une carte d'un autre tenant est écartée
  et signalée dans `erreurs`, jamais affichée.
- Lecture seule : rien n'est envoyé, rien n'est écrit dans les cartes ni dans Pilotage.

Fichier : GONA_MC_PDCA_FILE (défaut <profil>/refonte/pdca/pdca.json). Absent = onglet caché (autre installation).
Bibliothèque standard seulement.
"""
import json
import os
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo('Europe/Paris')
DOMAINES = ('lab3d', 'arpagona')
URGENCES = {'rouge': 'À faire aujourd\'hui', 'orange': 'Cette semaine', 'vert': 'Sans pression'}
TERMINEES = ('done', 'archived')
ECARTEE = object()   # carte d'un autre tenant : l'action liée n'est jamais affichée
SEUIL_ROUGE = 1     # échéance passée, aujourd'hui ou demain
SEUIL_ORANGE = 7    # dans la semaine


class PdcaError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def default_path():
    profile = Path(os.environ.get('GONA_MC_PROFILE') or Path.home() / '.hermes/profiles' / os.environ.get('GONA_MC_PROFILE_NAME', 'gpt5'))
    return Path(os.environ.get('GONA_MC_PDCA_FILE', str(profile / 'refonte/pdca/pdca.json')))


def urgence(echeance, today):
    """rouge : passée, aujourd'hui ou demain ; orange : dans les 7 jours ; vert : plus tard ou sans échéance."""
    if not echeance:
        return 'vert'
    try:
        reste = (date.fromisoformat(echeance) - today).days
    except (TypeError, ValueError):
        return 'vert'
    if reste <= SEUIL_ROUGE:
        return 'rouge'
    return 'orange' if reste <= SEUIL_ORANGE else 'vert'


def ligne_carte(body, cle):
    """Valeur d'une ligne « Clé : valeur » du corps d'une carte projet (vide si absente)."""
    prefix = cle.lower() + ' :'
    for line in (body or '').splitlines():
        if line.strip().lower().startswith(prefix):
            return line.split(':', 1)[1].strip()
    return ''


def _iso(texte):
    """Date ISO d'un texte « 03/12/2026 » ou « 2026-12-03 » ; None sinon."""
    texte = (texte or '').strip()
    for fmt in ('%Y-%m-%d', '%d/%m/%Y'):
        try:
            return datetime.strptime(texte[:10], fmt).date().isoformat()
        except ValueError:
            continue
    return None


class Pdca:
    def __init__(self, path=None, card=None, cards=None, pilotage=None):
        """card(id) -> dict|None ; cards() -> liste de cartes du board Pilotage ; pilotage() -> état de Pilotage ou None."""
        self.path = Path(path) if path else default_path()
        self.card = card or (lambda ident: None)
        self.cards = cards or (lambda: [])
        self.pilotage = pilotage or (lambda: None)

    @property
    def enabled(self):
        return self.path.is_file()

    def load(self):
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            raise PdcaError('PDCA non configuré sur cette installation', 404)
        except ValueError:
            raise PdcaError('Fichier PDCA illisible', 500)
        if not isinstance(data.get('domaines'), dict):
            raise PdcaError('Fichier PDCA invalide : « domaines » manquant', 500)
        return data

    # ---- cartes -------------------------------------------------------------------------------------------
    @staticmethod
    def _resume_carte(c):
        return {'id': c['id'], 'titre': c.get('title') or '', 'statut': c.get('status') or '',
                'attend_thibaud': c.get('block_kind') == 'needs_input'}

    def _carte_du_domaine(self, ident, tenant, erreurs):
        """Carte lue en lecture seule ; None si absente ou d'un autre tenant (cloisonnement)."""
        if not ident:
            return None
        try:
            c = self.card(ident)
        except Exception:
            c = None
        if not c:
            erreurs.append('carte introuvable : %s' % ident)
            return None
        if (c.get('tenant') or '') != tenant:
            erreurs.append('carte %s écartée : tenant %s ≠ %s' % (ident, c.get('tenant') or '?', tenant))
            return ECARTEE
        return c

    # ---- calcul -------------------------------------------------------------------------------------------
    def _prochaines(self, dom, tenant, today, erreurs):
        etat = self.pilotage() or {}
        actions = {a.get('id'): a for a in etat.get('actions', [])}
        out = []
        for e in dom.get('suite', []):
            pil = actions.get(e.get('pilotage')) if e.get('pilotage') else None
            if e.get('pilotage') and pil is None:
                erreurs.append('action de Pilotage introuvable : %s' % e['pilotage'])
            carte = self._carte_du_domaine(e.get('carte'), tenant, erreurs)
            if carte is ECARTEE:
                continue   # cloisonnement : ni la carte, ni l'action qui s'y rattache
            if pil is not None and pil.get('fait'):
                continue
            if pil is None and carte is not None and carte.get('status') in TERMINEES:
                continue
            if pil is None and not e.get('action') and carte is None:
                continue   # rien à afficher : ni action déclarée, ni carte lisible
            action = e.get('action') or (pil or {}).get('titre') or ligne_carte((carte or {}).get('body'), 'Prochaine action') \
                or (carte or {}).get('title') or ''
            echeance = e.get('echeance') or (pil or {}).get('date') or _iso(ligne_carte((carte or {}).get('body'), 'Échéance'))
            u = urgence(echeance, today)
            out.append({'action': action, 'duree': e.get('duree') or 'durée à estimer', 'echeance': echeance,
                        'urgence': u, 'urgence_libelle': URGENCES[u],
                        'carte': self._resume_carte(carte) if carte else None,
                        'pilotage': e.get('pilotage'), 'note': e.get('note') or ''})
        return out

    def _en_cours(self, tenant, dom, suite):
        """Do : cartes du board Pilotage pour CE tenant en focus (priorité 9), plus celles des prochaines actions."""
        exclues = set(dom.get('do_exclure') or [])
        res, vus = [], set()
        for c in self.cards():
            if (c.get('tenant') or '') == tenant and c.get('priority') == 9 and c.get('status') not in TERMINEES and c['id'] not in exclues:
                res.append(self._resume_carte(c)); vus.add(c['id'])
        for e in suite:
            if e['carte'] and e['carte']['id'] not in vus and e['carte']['statut'] not in TERMINEES:
                res.append(e['carte']); vus.add(e['carte']['id'])
        return res

    def snapshot(self, now=None):
        now = now or datetime.now(TZ)
        today = now.date()
        conf = self.load()
        out = {}
        for cle in DOMAINES:
            dom = conf['domaines'].get(cle)
            if not dom:
                continue
            tenant = dom.get('tenant') or cle
            erreurs = []
            suite = self._prochaines(dom, tenant, today, erreurs)
            plan = dict(dom.get('plan') or {})
            if plan.get('echeance'):
                plan['echeance_passee'] = plan['echeance'] < today.isoformat()
            out[cle] = {'nom': dom.get('nom') or cle.upper(), 'tenant': tenant,
                        'prochaine': suite[0] if suite else None, 'ensuite': suite[1:3],
                        'plan': plan, 'do': self._en_cours(tenant, dom, suite),
                        'check': dom.get('check') or [], 'act': dom.get('act') or [], 'erreurs': erreurs}
        return {'enabled': True, 'maj': conf.get('maj'), 'aujourdhui': today.isoformat(), 'domaines': out}
