"""PDCA : une ligne par projet, tous domaines. Une seule question par ligne, « quelle est la tâche suivante ? », avec une
urgence rouge/orange/vert.

Schéma v2 (05/12/2026) : `domaines` (clés libres, lues dans le fichier) → `projets` (liste) ; chaque projet porte son
nom, sa carte Pilotage/ombrelle éventuelle, son Plan, son Do (`suite`), son Check et son Act. L'ancien format v1 (un
bloc plan/suite/check/act directement sous le domaine) est lu et converti en mémoire en un projet par domaine.

Principes (demande du 03/12/2026) :
- Les cartes Kanban restent la source de vérité (titre, statut, tenant, lien). Le fichier de configuration ne garde que
  ce que les cartes ne portent pas : l'objectif chiffré (Plan), l'ordre des prochaines actions, les indicateurs relevés
  à la main (Check) et les ajustements décidés (Act). Aucune carte n'est recopiée.
- Une action peut renvoyer à une action de Pilotage (`pilotage`) : son titre et sa date viennent alors de l'état de
  Pilotage, et elle disparaît de la file dès qu'elle est cochée. Sans lien, elle disparaît quand sa carte est terminée.
- Cloisonnement : une carte n'apparaît que dans le domaine de son tenant. Une carte d'un autre tenant est écartée
  et signalée dans `erreurs`, jamais affichée.
- Lecture seule : rien n'est envoyé, rien n'est écrit dans les cartes ni dans Pilotage.

Fichier : un par compte, sous le dossier de données du compte (perso.py). Absent = module vide, import volontaire possible.
Bibliothèque standard seulement.
"""
import json
import os
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo('Europe/Paris')
VERSION = 2
URGENCES = {'rouge': 'À faire aujourd\'hui', 'orange': 'Cette semaine', 'vert': 'Sans pression'}
TERMINEES = ('done', 'archived')
ECARTEE = object()   # carte d'un autre tenant : l'action liée n'est jamais affichée
SEUIL_ROUGE = 1     # échéance passée, aujourd'hui ou demain
SEUIL_ORANGE = 7    # dans la semaine
RANG = {'rouge': 0, 'orange': 1, 'vert': 2}
BLOC_V1 = ('plan', 'suite', 'check', 'act', 'do_exclure')


class PdcaError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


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


def migrer(conf):
    """Format v1 → v2 sans perte (copie ; un fichier déjà en v2 est rendu tel quel).

    Un domaine v1 devient un domaine v2 avec un seul projet (id = clé du domaine) qui reprend plan, suite, check, act et
    do_exclure ; `do_focus` garde l'ancien Do (cartes en focus du tenant). Idempotent.
    """
    out = dict(conf)
    doms = {}
    for cle, dom in (conf.get('domaines') or {}).items():
        if not isinstance(dom, dict):
            raise PdcaError('Fichier PDCA invalide : domaine « %s » illisible' % cle, 500)
        if isinstance(dom.get('projets'), list):
            doms[cle] = dom
            continue
        if 'projets' in dom:
            raise PdcaError('Fichier PDCA invalide : « projets » du domaine %s doit être une liste' % cle, 500)
        nom = dom.get('nom') or cle.upper()
        projet = {'id': cle, 'nom': nom, 'do_focus': True}
        projet.update({k: dom[k] for k in BLOC_V1 if k in dom})
        doms[cle] = {**{k: v for k, v in dom.items() if k not in BLOC_V1}, 'projets': [projet]}
    out['domaines'] = doms
    out['version'] = VERSION
    return out


class Pdca:
    def __init__(self, path, card=None, cards=None, pilotage=None):
        """card(id) -> dict|None ; cards() -> liste de cartes du board Pilotage ; pilotage() -> état de Pilotage ou None."""
        self.path = Path(path)
        self.card = card or (lambda ident: None)
        self.cards = cards or (lambda: [])
        self.pilotage = pilotage or (lambda: None)

    @property
    def enabled(self):
        return self.path.is_file()

    def ecrire(self, conf):
        """Import volontaire d'une configuration (format v1 ou v2) : validée, puis écrite d'un bloc (fichier privé)."""
        if not isinstance(conf, dict) or not isinstance(conf.get('domaines'), dict):
            raise PdcaError('Configuration invalide : « domaines » manquant', 422)
        conf = migrer(conf)
        for cle, dom in conf['domaines'].items():
            ids = [p.get('id') if isinstance(p, dict) else None for p in dom['projets']]
            if not all(isinstance(i, str) and i for i in ids) or len(set(ids)) != len(ids):
                raise PdcaError('Configuration invalide : projet sans identifiant ou en double dans « %s »' % cle, 422)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + '.tmp')
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(conf, f, ensure_ascii=False, indent=1)
            f.write('\n')
        os.replace(str(tmp), str(self.path))
        return {'ok': True, 'domaines': len(conf['domaines']), 'projets': sum(len(x['projets']) for x in conf['domaines'].values())}

    def load(self):
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            raise PdcaError('PDCA non configuré sur cette installation', 404)
        except ValueError:
            raise PdcaError('Fichier PDCA illisible', 500)
        if not isinstance(data, dict) or not isinstance(data.get('domaines'), dict):
            raise PdcaError('Fichier PDCA invalide : « domaines » manquant', 500)
        return migrer(data)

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
    def _etapes(self, dom, tenant, erreurs):
        """Étapes de la `suite` d'un projet, dans l'ordre du fichier : (entrée, action Pilotage, carte, faite).
        Carte d'un autre tenant écartée (cloisonnement) ; entrée sans rien à afficher ignorée."""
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
            if pil is None and not e.get('action') and carte is None:
                continue   # rien à afficher : ni action déclarée, ni carte lisible
            faite = bool(pil.get('fait')) if pil is not None else bool(carte is not None and carte.get('status') in TERMINEES)
            out.append((e, pil, carte, faite))
        return out

    def _prochaines(self, dom, tenant, today, erreurs):
        """`dom` = un projet : seule sa clé `suite` compte."""
        out = []
        for e, pil, carte, faite in self._etapes(dom, tenant, erreurs):
            if faite:
                continue
            action = e.get('action') or (pil or {}).get('titre') or ligne_carte((carte or {}).get('body'), 'Prochaine action') \
                or (carte or {}).get('title') or ''
            echeance = e.get('echeance') or (pil or {}).get('date') or _iso(ligne_carte((carte or {}).get('body'), 'Échéance'))
            u = urgence(echeance, today)
            out.append({'action': action, 'duree': e.get('duree') or 'durée à estimer', 'echeance': echeance,
                        'urgence': u, 'urgence_libelle': URGENCES[u],
                        'carte': self._resume_carte(carte) if carte else None,
                        'pilotage': e.get('pilotage'), 'note': e.get('note') or ''})
        return out

    def _progression(self, dom, tenant):
        """Étapes de la suite déjà faites / total (action Pilotage cochée, ou carte terminée)."""
        etapes = self._etapes(dom, tenant, [])
        return {'fait': sum(1 for x in etapes if x[3]), 'total': len(etapes)}

    def _en_cours(self, tenant, projet, suite):
        """Do : cartes de la suite du projet ; plus les cartes en focus (priorité 9) du tenant si `do_focus` (projet unique du domaine)."""
        exclues = set(projet.get('do_exclure') or [])
        res, vus = [], set()
        if projet.get('do_focus'):
            for c in self.cards():
                if (c.get('tenant') or '') == tenant and c.get('priority') == 9 and c.get('status') not in TERMINEES and c['id'] not in exclues:
                    res.append(self._resume_carte(c)); vus.add(c['id'])
        for e in suite:
            if e['carte'] and e['carte']['id'] not in vus and e['carte']['statut'] not in TERMINEES:
                res.append(e['carte']); vus.add(e['carte']['id'])
        return res

    def _projet(self, cle, dom, tenant, projet, today):
        erreurs = []
        suite = self._prochaines(projet, tenant, today, erreurs)
        plan = dict(projet.get('plan') or {})
        if plan.get('echeance'):
            plan['echeance_passee'] = plan['echeance'] < today.isoformat()
        carte = self._carte_du_domaine(projet.get('carte'), tenant, erreurs)
        carte = None if carte is ECARTEE else carte
        prochaine = suite[0] if suite else None
        return {'id': projet['id'], 'nom': projet.get('nom') or projet['id'], 'domaine': cle, 'domaine_nom': dom.get('nom') or cle.upper(),
                'tenant': tenant, 'carte': self._resume_carte(carte) if carte else None,
                'urgence': prochaine['urgence'] if prochaine else None,
                'prochaine': prochaine, 'ensuite': suite[1:3], 'plan': plan, 'do': self._en_cours(tenant, projet, suite),
                'check': projet.get('check') or [], 'act': projet.get('act') or [], 'erreurs': erreurs,
                'court': projet.get('court') or (projet.get('nom') or projet['id']).split(' — ')[0].strip(),
                'jalon': plan.get('jalon') or '', 'progression': self._progression(projet, tenant)}

    def snapshot(self, now=None):
        now = now or datetime.now(TZ)
        today = now.date()
        conf = self.load()
        out = {}
        for cle, dom in conf['domaines'].items():
            tenant = dom.get('tenant') or cle
            projets, vus = [], set()
            for brut in dom['projets']:
                if not isinstance(brut, dict) or not brut.get('id') or brut['id'] in vus:
                    raise PdcaError('Fichier PDCA invalide : projet sans identifiant ou en double dans %s' % cle, 500)
                vus.add(brut['id'])
                projets.append(self._projet(cle, dom, tenant, brut, today))
            projets.sort(key=lambda x: RANG.get(x['urgence'], 3))   # tri stable : à urgence égale, l'ordre du fichier
            urgences = [x['urgence'] for x in projets if x['urgence']]
            out[cle] = {'nom': dom.get('nom') or cle.upper(), 'tenant': tenant, 'projets': projets,
                        'urgence': min(urgences, key=RANG.get) if urgences else None}
        return {'enabled': True, 'version': VERSION, 'maj': conf.get('maj'), 'aujourdhui': today.isoformat(), 'domaines': out}


def progression_projets(snap):
    """Vue à plat pour le bandeau de Cap : un projet par ligne, plus urgent d'abord ; les projets sans étape sont omis."""
    lignes = [{'id': p['id'], 'nom': p['court'], 'jalon': p['jalon'], 'fait': p['progression']['fait'],
               'total': p['progression']['total'], 'urgence': p['urgence']}
              for d in (snap.get('domaines') or {}).values() for p in d['projets'] if p['progression']['total']]
    lignes.sort(key=lambda x: RANG.get(x['urgence'], 3))
    return lignes

