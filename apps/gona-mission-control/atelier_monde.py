"""L'Atelier V2 — monde de démonstration (simulation locale, aucun agent réel).

Le scénario DÉMO rejoue le parcours décrit par Thibaud :
  Réception → Astra (pilotage) prend l'ordre → transmet à DeepSeek (production)
  → DeepSeek travaille à son poste → livrable remis à Astra (contrôle qualité)
  → dossier déposé au bureau « À toi » → validation humaine → expédition aux archives.

Règles :
- aucune écriture Kanban, aucun appel de modèle, aucune publication externe ;
- un agent qui attend ne simule pas le travail (état « attente », pas d'animation
  de travail) ;
- chaque transition produit un événement numéroté (`seq`) rejouable après
  reconnexion (rattrapage sans doublon : le client ignore tout `seq` déjà vu) ;
- une consigne déposée est d'abord « déposée », puis « prise en compte » par
  l'agent simulé ; l'état est visible à chaque étape.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

PARIS = ZoneInfo('Europe/Paris')

# Géométrie des pièces (unités de grille, identiques au client web/atelier.js).
ROOMS = {
    'reception': {'x0': 0.0, 'y0': 8.0, 'x1': 4.0, 'y1': 11.0, 'label': 'Réception'},
    'production': {'x0': 6.0, 'y0': 5.0, 'x1': 13.0, 'y1': 11.0, 'label': 'Production'},
    'atoi': {'x0': 5.0, 'y0': 0.0, 'x1': 8.0, 'y1': 3.0, 'label': 'À toi'},
    'reporte': {'x0': 10.0, 'y0': 0.0, 'x1': 13.0, 'y1': 3.0, 'label': 'Reporté'},
    'termine': {'x0': 15.0, 'y0': 3.0, 'x1': 19.0, 'y1': 7.0, 'label': 'Terminé'},
}

# Points remarquables du monde DÉMO (grille).
SPOTS = {
    'astra_poste': (11.4, 8.2),
    'ds_poste': (9.0, 8.6),
    'ds_remise': (9.0, 7.8),
    'astra_remise': (11.4, 7.4),
    'reception_quai': (1.6, 10.0),
    'reception_pick': (1.6, 9.4),
    'bureau_atoi': (6.6, 1.6),
    'depot_atoi': (6.6, 1.5),
    'quai_expedition': (17.0, 5.2),
    'reporte_etagere': (11.5, 1.4),
}

ETAPES = [
    ('recu', 'Ordre reçu au bureau de réception'),
    ('affecte', 'Affecté à Astra'),
    ('production', 'Pris en charge par DeepSeek'),
    ('controle', 'Contrôle qualité par Astra'),
    ('decision', 'Décision humaine dans À toi'),
    ('expedie', 'Expédié aux archives'),
]

ETAT_AGENT = {
    'attente': 'en attente',
    'deplacement': 'se déplace',
    'portage': 'porte un dossier',
    'travail': 'travaille à son poste',
    'transmission': 'transmet un livrable',
}


def _iso(ts):
    return datetime.fromtimestamp(ts, PARIS).isoformat(timespec='seconds')


class MondeDemo:
    """Monde de démonstration en mémoire. Un seul verrou, un seul état."""

    def __init__(self):
        self.verrou = threading.RLock()
        self.seq = 0
        self.events = []
        self.journal = []
        self.consignes = []
        self.priorite = 0
        self.prochain_of = 2
        self._echeances = []  # (quand, fn)
        self.horloge = time.time
        self.t0 = self.horloge()
        self.agents = {
            'astra': {'id': 'astra', 'nom': 'Astra 6.3', 'modele': 'Astra 6.3',
                      'modele_id': 'gpt-6.3-astra', 'role': 'Pilotage & contrôle qualité',
                      'etat': 'attente', 'zone': 'production',
                      'pos': list(SPOTS['astra_poste']), 'cible': list(SPOTS['astra_poste']),
                      'tache': None, 'consigne': None},
            'ds': {'id': 'ds', 'nom': 'DeepSeek V4.1 Flash', 'modele': 'DeepSeek V4.1 Flash',
                   'modele_id': 'deepseek-v4.1-flash', 'role': 'Production',
                   'etat': 'attente', 'zone': 'production',
                   'pos': list(SPOTS['ds_poste']), 'cible': list(SPOTS['ds_poste']),
                   'tache': None, 'consigne': None},
        }
        self.taches = {}
        self.phase = 'init'
        self._creer_of('of-1', 'Ordre de fabrication — Devis vocal (démo)')
        self._planifier(2.0, self._astra_vers_reception)

    # -- journal / planificateur -----------------------------------------------------------------
    def _evenement(self, kind, tache=None, texte='', zone=None):
        self.seq += 1
        ev = {'id': self.seq, 'at': _iso(self.horloge()), 'kind': kind, 'tache': tache,
              'zone': zone, 'texte': texte}
        self.events.append(ev)
        if len(self.events) > 4000:
            del self.events[:2000]
        self.journal.append({'at': ev['at'], 'kind': kind, 'tache': tache, 'texte': texte})
        del self.journal[:-40]
        return ev

    def _planifier(self, delai, fn):
        self._echeances.append((self.horloge() + delai, fn))

    def tick(self, now=None):
        now = now or self.horloge()
        with self.verrou:
            for _ in range(50):
                du = None
                for i, (quand, fn) in enumerate(self._echeances):
                    if quand <= now:
                        du = (i, fn)
                        break
                if not du:
                    break
                i, fn = du
                self._echeances.pop(i)
                fn()
        return self.curseur()

    def curseur(self):
        with self.verrou:
            return self.seq

    def events_apres(self, apres=0, limite=500):
        with self.verrou:
            return [e for e in self.events if e['id'] > apres][:limite], self.seq

    # -- tâches -------------------------------------------------------------------------------
    def _creer_of(self, tid, titre):
        t = {'key': 'demo/' + tid, 'id': tid, 'board': 'demo', 'titre': titre,
             'zone': 'reception', 'etat': 'arrive', 'etat_label': 'arrivé en réception',
             'pos': list(SPOTS['reception_quai']), 'porteur': None, 'priorite': self.priorite,
             'etapes': [], 'historique': [], 'agent_id': None, 'modele': None,
             'origine': 'Démonstration — aucun agent réel', 'lot': None, 'badges': ['démo'],
             'actions': ['consigne', 'priorite'] + (['reporter'] if tid != 'of-1' else []), 'disparue': False,
             'brut': {'status': 'demo'}}
        for code, label in ETAPES:
            t['etapes'].append({'code': code, 'label': label, 'fait': False, 'at': None})
        t['etapes'][0]['fait'] = True
        t['etapes'][0]['at'] = _iso(self.horloge())
        t['historique'].append({'at': _iso(self.horloge()), 'kind': 'creation',
                                'texte': 'Ordre de fabrication créé au bureau de réception'})
        self.taches[tid] = t
        self._evenement('creation', tid, 'ordre de fabrication créé en réception', 'reception')
        return t

    def _etape(self, tid, code):
        t = self.taches[tid]
        for e in t['etapes']:
            if e['code'] == code and not e['fait']:
                e['fait'] = True
                e['at'] = _iso(self.horloge())

    def _hist(self, tid, kind, texte):
        self.taches[tid]['historique'].append({'at': _iso(self.horloge()), 'kind': kind, 'texte': texte})
        del self.taches[tid]['historique'][:-30]

    # -- déroulé DÉMO ---------------------------------------------------------------------------
    def _astra_vers_reception(self):
        self.phase = 'prise'
        a, ds = self.agents['astra'], self.agents['ds']
        a['cible'] = list(SPOTS['reception_pick'])
        a['etat'] = 'deplacement'
        self._evenement('affectation', 'of-1', 'Astra part chercher l’ordre de fabrication en réception', 'production')
        self._planifier(4.0, self._astra_prend)

    def _astra_prend(self):
        a, t = self.agents['astra'], self.taches['of-1']
        a['zone'] = 'reception'
        t['porteur'] = 'astra'
        t['etat'] = 'transit'
        t['etat_label'] = 'porté par Astra'
        t['pos'] = list(SPOTS['reception_pick'])
        self._etape('of-1', 'affecte')
        self._hist('of-1', 'affectation', 'Pris en charge par Astra')
        a['tache'] = 'demo/of-1'
        a['etat'] = 'portage'
        a['cible'] = list(SPOTS['ds_remise'])
        self._evenement('affectation', 'of-1', 'Astra porte le dossier vers le poste de production', 'production')
        self._planifier(5.5, self._transmission_ds)

    def _transmission_ds(self):
        a, ds, t = self.agents['astra'], self.agents['ds'], self.taches['of-1']
        a['cible'] = list(SPOTS['astra_poste'])
        a['zone'] = 'production'
        a['etat'] = 'attente'
        a['tache'] = None
        t['porteur'] = None
        t['zone'] = 'production'
        t['etat'] = 'en_production'
        t['etat_label'] = 'en production — DeepSeek'
        t['pos'] = list(SPOTS['ds_remise'])
        t['agent_id'] = 'ds'
        t['modele'] = ds['modele']
        self._etape('of-1', 'production')
        self._hist('of-1', 'transmission', 'Remis à DeepSeek au poste de production')
        ds['etat'] = 'travail'
        ds['tache'] = 'demo/of-1'
        self._evenement('transmission', 'of-1', 'Astra transmet l’ordre de fabrication à DeepSeek', 'production')
        self._planifier(7.0, self._ds_livre)

    def _ds_livre(self):
        ds, t = self.agents['ds'], self.taches['of-1']
        ds['etat'] = 'portage'
        ds['cible'] = list(SPOTS['astra_remise'])
        t['porteur'] = 'ds'
        t['etat'] = 'livraison'
        t['etat_label'] = 'livrable porté par DeepSeek'
        self._hist('of-1', 'etape', 'DeepSeek transmet le livrable à Astra')
        self._evenement('etape', 'of-1', 'DeepSeek livre le travail à Astra pour contrôle qualité', 'production')
        self._planifier(4.0, self._remise_astra)

    def _remise_astra(self):
        ds, astra, t = self.agents['ds'], self.agents['astra'], self.taches['of-1']
        ds['cible'] = list(SPOTS['ds_poste'])
        ds['zone'] = 'production'
        ds['etat'] = 'attente'
        ds['tache'] = None
        t['porteur'] = None
        t['pos'] = list(SPOTS['astra_remise'])
        t['etat'] = 'controle'
        t['etat_label'] = 'contrôle qualité — Astra'
        t['agent_id'] = 'astra'
        t['modele'] = astra['modele']
        astra['etat'] = 'travail'
        astra['tache'] = 'demo/of-1'
        self._etape('of-1', 'controle')
        self._hist('of-1', 'etape', 'Contrôle qualité par Astra')
        self._evenement('etape', 'of-1', 'Astra contrôle le livrable', 'production')
        self._planifier(5.0, self._astra_vers_atoi)

    def _astra_vers_atoi(self):
        astra, t = self.agents['astra'], self.taches['of-1']
        astra['etat'] = 'portage'
        astra['cible'] = list(SPOTS['bureau_atoi'])
        t['porteur'] = 'astra'
        t['etat'] = 'transit'
        t['etat_label'] = 'porté vers le bureau À toi'
        self._hist('of-1', 'etape', 'Dossier porté au bureau de validation humaine')
        self._evenement('etape', 'of-1', 'Astra dépose le dossier au bureau À toi', 'production')
        self._planifier(6.0, self._depose_atoi)

    def _depose_atoi(self):
        astra, t = self.agents['astra'], self.taches['of-1']
        astra['zone'] = 'production'
        astra['etat'] = 'attente'
        astra['cible'] = list(SPOTS['astra_poste'])
        astra['tache'] = None
        t['porteur'] = None
        t['zone'] = 'atoi'
        t['pos'] = list(SPOTS['depot_atoi'])
        t['etat'] = 'attente_decision'
        t['etat_label'] = 'décision humaine attendue dans À toi'
        t['agent_id'] = None
        t['actions'] = ['consigne', 'priorite', 'valider', 'refuser']
        self.phase = 'attente'
        self._etape('of-1', 'decision')
        self._hist('of-1', 'decision', 'Déposé au bureau À toi — validation humaine attendue')
        self._evenement('decision_attendue', 'of-1', 'dossier au bureau À toi : validation ou refus attendu', 'atoi')

    # -- décisions humaines (DÉMO) ----------------------------------------------------------------
    def valider(self, tid='of-1'):
        with self.verrou:
            t = self.taches.get(tid)
            if not t or t['zone'] != 'atoi' or t['etat'] != 'attente_decision':
                return {'ok': False, 'erreur': 'aucun dossier en attente de validation dans À toi'}
            astra = self.agents['astra']
            astra['etat'] = 'deplacement'
            astra['cible'] = list(SPOTS['bureau_atoi'])
            t['etat'] = 'valide'
            t['etat_label'] = 'validé — expédition en cours'
            t['actions'] = ['consigne', 'priorite']
            self._hist(tid, 'decision', 'Validé par Thibaud (démonstration)')
            self._evenement('decision', tid, 'décision humaine : validé', 'atoi')
            self._planifier(3.5, lambda: self._expedier(tid))
            return {'ok': True, 'etat': 'valide', 'etat_label': 'validé — expédition en cours'}

    def _expedier(self, tid):
        astra, t = self.agents['astra'], self.taches[tid]
        astra['etat'] = 'portage'
        astra['cible'] = list(SPOTS['quai_expedition'])
        astra['zone'] = 'termine'
        t['porteur'] = 'astra'
        t['zone'] = 'termine'
        t['etat'] = 'expedition'
        t['etat_label'] = 'porté au quai d’expédition'
        self._planifier(7.0, lambda: self._pose_quai(tid))

    def _pose_quai(self, tid):
        astra, t = self.agents['astra'], self.taches[tid]
        astra['cible'] = list(SPOTS['astra_poste'])
        astra['zone'] = 'production'
        astra['etat'] = 'attente'
        t['porteur'] = None
        t['zone'] = 'termine'
        t['pos'] = list(SPOTS['quai_expedition'])
        t['etat'] = 'expedie'
        t['etat_label'] = 'expédié — sortie vers les archives'
        self._etape(tid, 'expedie')
        self._hist(tid, 'resultat', 'Expédié aux archives')
        self._evenement('resultat', tid, 'dossier expédié aux archives', 'termine')
        self._planifier(5.0, lambda: self._archiver(tid))

    def _archiver(self, tid):
        t = self.taches[tid]
        t['disparue'] = True
        t['zone'] = 'archive'
        t['etat'] = 'archive'
        t['etat_label'] = 'archivé (hors scène)'
        self.phase = 'termine'
        self._hist(tid, 'resultat', 'Sorti de la scène — archivé')
        self._evenement('resultat', tid, 'dossier archivé, retiré de la scène (pas d’accumulation)', 'termine')

    def refuser(self, tid='of-1'):
        with self.verrou:
            t = self.taches.get(tid)
            if not t or t['zone'] != 'atoi' or t['etat'] != 'attente_decision':
                return {'ok': False, 'erreur': 'aucun dossier en attente de validation dans À toi'}
            astra = self.agents['astra']
            astra['etat'] = 'deplacement'
            astra['cible'] = list(SPOTS['bureau_atoi'])
            t['etat'] = 'refuse'
            t['etat_label'] = 'refusé — retour en production'
            t['actions'] = ['consigne', 'priorite']
            self._hist(tid, 'decision', 'Refusé par Thibaud (démonstration)')
            self._evenement('decision', tid, 'décision humaine : refusé — retour en production', 'atoi')
            self._planifier(3.0, lambda: self._retour_production(tid))
            return {'ok': True, 'etat': 'refuse', 'etat_label': 'refusé — retour en production'}

    def _retour_production(self, tid):
        astra, ds, t = self.agents['astra'], self.agents['ds'], self.taches[tid]
        astra['etat'] = 'portage'
        astra['cible'] = list(SPOTS['ds_remise'])
        t['porteur'] = 'astra'
        t['zone'] = 'transit'
        t['etat'] = 'transit'
        t['etat_label'] = 'retour en production'
        self._planifier(6.0, lambda: self._reprise_ds(tid))

    def _reprise_ds(self, tid):
        astra, ds, t = self.agents['astra'], self.agents['ds'], self.taches[tid]
        astra['cible'] = list(SPOTS['astra_poste'])
        astra['zone'] = 'production'
        astra['etat'] = 'attente'
        t['porteur'] = None
        t['zone'] = 'production'
        t['pos'] = list(SPOTS['ds_remise'])
        t['etat'] = 'en_production'
        t['etat_label'] = 'correction en cours — DeepSeek'
        t['agent_id'] = 'ds'
        t['modele'] = ds['modele']
        self._etape(tid, 'controle')  # déjà acquis : le dossier a été contrôlé
        t['etapes'][3]['fait'] = True
        t['etapes'][4]['fait'] = False  # nouvelle décision à venir
        ds['etat'] = 'travail'
        ds['tache'] = 'demo/' + tid
        self._hist(tid, 'etape', 'Correction demandée — retour au poste de production')
        self._evenement('etape', tid, 'retour en production après refus', 'production')
        self._planifier(6.0, lambda: self._ds_livre_pour(tid))

    def _ds_livre_pour(self, tid):
        t = self.taches[tid]
        ds = self.agents['ds']
        ds['etat'] = 'portage'
        ds['cible'] = list(SPOTS['astra_remise'])
        t['porteur'] = 'ds'
        t['etat'] = 'livraison'
        t['etat_label'] = 'livrable corrigé porté par DeepSeek'
        self._planifier(4.0, lambda: self._remise_astra_pour(tid))

    def _remise_astra_pour(self, tid):
        ds, astra, t = self.agents['ds'], self.agents['astra'], self.taches[tid]
        ds['cible'] = list(SPOTS['ds_poste'])
        ds['etat'] = 'attente'
        ds['tache'] = None
        t['porteur'] = None
        t['pos'] = list(SPOTS['astra_remise'])
        t['etat'] = 'controle'
        t['etat_label'] = 'contrôle qualité — Astra'
        t['agent_id'] = 'astra'
        t['modele'] = astra['modele']
        astra['etat'] = 'travail'
        astra['tache'] = 'demo/' + tid
        self._hist(tid, 'etape', 'Deuxième contrôle qualité par Astra')
        self._evenement('etape', tid, 'Astra contrôle à nouveau le livrable', 'production')
        self._planifier(5.0, lambda: self._vers_atoi_pour(tid))

    def _vers_atoi_pour(self, tid):
        astra, t = self.agents['astra'], self.taches[tid]
        astra['etat'] = 'portage'
        astra['cible'] = list(SPOTS['bureau_atoi'])
        t['porteur'] = 'astra'
        t['etat'] = 'transit'
        t['etat_label'] = 'porté vers le bureau À toi'
        self._planifier(6.0, lambda: self._depose_atoi_pour(tid))

    def _depose_atoi_pour(self, tid):
        astra, t = self.agents['astra'], self.taches[tid]
        astra['zone'] = 'production'
        astra['etat'] = 'attente'
        astra['cible'] = list(SPOTS['astra_poste'])
        astra['tache'] = None
        t['porteur'] = None
        t['zone'] = 'atoi'
        t['pos'] = list(SPOTS['depot_atoi'])
        t['etat'] = 'attente_decision'
        t['etat_label'] = 'décision humaine attendue dans À toi'
        t['agent_id'] = None
        t['actions'] = ['consigne', 'priorite', 'valider', 'refuser']
        self.phase = 'attente'
        self._etape(tid, 'decision')
        self._hist(tid, 'decision', 'Déposé au bureau À toi — nouvelle décision attendue')
        self._evenement('decision_attendue', tid, 'dossier de retour au bureau À toi', 'atoi')

    # -- commandes DÉMO ---------------------------------------------------------------------------
    def commander(self, commande, params):
        with self.verrou:
            if commande == 'consigne':
                return self._cmd_consigne(params)
            if commande == 'priorite':
                return self._cmd_priorite(params)
            if commande == 'valider':
                return self.valider(params.get('tache') or 'of-1')
            if commande == 'refuser':
                return self.refuser(params.get('tache') or 'of-1')
            if commande == 'ordre':
                return self._cmd_ordre(params)
            if commande == 'reporter':
                return self._cmd_reporter(params)
            if commande == 'reprendre':
                return self._cmd_reprendre(params)
            return {'ok': False, 'erreur': 'commande inconnue en démonstration : %s' % commande}

    def _cmd_consigne(self, params):
        aid = params.get('agent')
        texte = ' '.join(str(params.get('texte') or '').split())[:2000]
        if not texte:
            return {'ok': False, 'erreur': 'consigne vide'}
        a = self.agents.get(aid)
        t = self.taches.get('of-1')
        if a is None and params.get('tache'):
            for ag in self.agents.values():
                if ag.get('tache') == 'demo/' + params['tache']:
                    a = ag
        if a is None:
            return {'ok': False, 'erreur': 'agent inconnu en démonstration'}
        cid = len(self.consignes) + 1
        c = {'id': cid, 'monde': 'demo', 'agent': a['id'], 'agent_nom': a['nom'],
             'tache': (a.get('tache') or (t['key'] if t else None)),
             'texte': texte, 'at': _iso(self.horloge()), 'etat': 'deposee',
             'etat_label': 'déposée — en attente de lecture par l’agent (simulation)'}
        self.consignes.append(c)
        self.journal.append({'at': c['at'], 'kind': 'consigne', 'tache': 'of-1',
                             'texte': 'Consigne déposée pour %s : %s' % (a['nom'], texte[:90])})
        self._evenement('consigne', 'of-1', 'consigne déposée pour %s' % a['nom'], a.get('zone'))
        self._planifier(1.5, lambda: self._accuser_consigne(cid))
        return {'ok': True, 'commande': 'consigne', 'id': c['id'], 'etat': 'deposee',
                'etat_label': c['etat_label'], 'simulation': True,
                'confirmation': 'consigne enregistrée dans la simulation ; prise en compte annoncée par l’agent sous 2 s'}

    def _accuser_consigne(self, cid):
        c = next((x for x in self.consignes if x['id'] == cid), None)
        if not c:
            return
        c['etat'] = 'prise_en_compte'
        c['etat_label'] = 'prise en compte par %s (simulation)' % c['agent_nom']
        c['pris_en_compte_at'] = _iso(self.horloge())
        a = self.agents.get(c['agent'])
        if a:
            a['consigne'] = {'id': c['id'], 'texte': c['texte'], 'etat': 'prise_en_compte',
                             'at': c['pris_en_compte_at']}
        self._hist('of-1', 'consigne', 'Consigne prise en compte par %s : %s' % (c['agent_nom'], c['texte'][:90]))
        self._evenement('consigne', 'of-1', 'consigne prise en compte par %s' % c['agent_nom'],
                        a.get('zone') if a else None)

    def _cmd_priorite(self, params):
        tid = params.get('tache') or 'of-1'
        t = self.taches.get(tid)
        if not t:
            return {'ok': False, 'erreur': 'tâche inconnue en démonstration'}
        try:
            n = int(params.get('priorite'))
        except (TypeError, ValueError):
            return {'ok': False, 'erreur': 'priorité invalide'}
        n = max(0, min(100, n))
        ancienne = t['priorite']
        t['priorite'] = n
        self._hist(tid, 'priorite', 'Priorité changée : %s → %s' % (ancienne, n))
        self._evenement('priorite', tid, 'priorité %s → %s' % (ancienne, n), t['zone'])
        return {'ok': True, 'commande': 'priorite', 'ancienne': ancienne, 'nouvelle': n,
                'confirmation': 'priorité du dossier %s passée de %s à %s (simulation)' % (t['key'], ancienne, n)}

    def _cmd_ordre(self, params):
        titre = ' '.join(str(params.get('titre') or '').split())[:160]
        if len(titre) < 4:
            return {'ok': False, 'erreur': 'titre d’ordre de fabrication trop court (4 caractères minimum)'}
        tid = 'of-%d' % self.prochain_of
        self.prochain_of += 1
        self._creer_of(tid, titre)
        return {'ok': True, 'commande': 'ordre', 'tache': 'demo/' + tid, 'titre': titre,
                'confirmation': 'ordre de fabrication %s créé en réception (simulation, aucun agent réel)' % tid}

    def _cmd_reporter(self, params):
        tid = str(params.get('tache') or '')
        t = self.taches.get(tid)
        if not t:
            return {'ok': False, 'erreur': 'tâche inconnue en démonstration'}
        if t['disparue'] or t['zone'] == 'reporte':
            return {'ok': False, 'etat': 'refusee', 'etat_label': 'report refusé',
                    'erreur': 'dossier déjà reporté ou archivé'}
        if t['zone'] != 'reception' or tid == 'of-1':
            return {'ok': False, 'etat': 'refusee', 'etat_label': 'report refusé',
                    'erreur': 'en démonstration, on ne reporte qu’un ordre resté en Réception'}
        t['zone'] = 'reporte'
        t['etat'] = 'reporte'
        t['etat_label'] = 'reporté — en attente (simulation)'
        t['pos'] = list(SPOTS['reporte_etagere'])
        t['actions'] = ['reprendre', 'priorite']
        self._hist(tid, 'report', 'Dossier reporté au stockage (simulation)')
        self._evenement('report', tid, 'dossier reporté au stockage', 'reporte')
        return {'ok': True, 'commande': 'reporter', 'etat': 'reportee',
                'etat_label': 'dossier reporté (simulation)',
                'confirmation': 'dossier %s reporté au stockage (simulation, aucun effet réel)' % tid}

    def _cmd_reprendre(self, params):
        tid = str(params.get('tache') or '')
        t = self.taches.get(tid)
        if not t:
            return {'ok': False, 'erreur': 'tâche inconnue en démonstration'}
        if t['zone'] != 'reporte':
            return {'ok': False, 'etat': 'refusee', 'etat_label': 'reprise refusée',
                    'erreur': 'dossier non reporté en démonstration'}
        t['zone'] = 'reception'
        t['etat'] = 'arrive'
        t['etat_label'] = 'repris — de retour en réception (simulation)'
        t['pos'] = list(SPOTS['reception_quai'])
        t['actions'] = ['consigne', 'priorite', 'reporter']
        self._hist(tid, 'reprise', 'Dossier repris depuis le stockage (simulation)')
        self._evenement('reprise', tid, 'dossier repris et remis en réception', 'reception')
        return {'ok': True, 'commande': 'reprendre', 'etat': 'reprise',
                'etat_label': 'dossier remis en réception (simulation)',
                'confirmation': 'dossier %s repris et remis en réception (simulation)' % tid}

    # -- lecture --------------------------------------------------------------------------------
    def snapshot(self):
        with self.verrou:
            prevent = self.horloge()
            self.tick(prevent)
            taches = []
            for t in self.taches.values():
                etapes = [{'label': e['label'], 'fait': e['fait']} for e in t['etapes']]
                faites = sum(1 for e in t['etapes'] if e['fait'])
                taches.append({
                    'key': t['key'], 'id': t['id'], 'board': t['board'], 'titre': t['titre'],
                    'zone': t['zone'], 'etat': t['etat'], 'etat_label': t['etat_label'],
                    'pos': list(t['pos']), 'porteur': t['porteur'], 'priorite': t['priorite'],
                    'etapes': etapes, 'progression': {'faites': faites, 'total': len(etapes)},
                    'agent_id': t['agent_id'], 'modele': t['modele'], 'origine': t['origine'],
                    'lot': t['lot'], 'badges': list(t['badges']), 'actions': list(t['actions']),
                    'disparue': bool(t['disparue']), 'historique': list(t['historique'][-10:]),
                    'brut': t['brut'],
                })
            agents = []
            for a in self.agents.values():
                ag = dict(a)
                ag['etat_label'] = ETAT_AGENT.get(a['etat'], a['etat'])
                ag['zone_label'] = ROOMS.get(a.get('zone') or '', {}).get('label', '')
                agents.append(ag)
            return {
                'ok': True, 'monde': 'demo', 'demo': True, 'board': 'demo',
                'etiquette': 'DÉMO — scénario simulé, aucun agent réel, aucune écriture Kanban',
                'bandeau': 'Scénario de démonstration : aucune écriture réelle, aucun appel de modèle. '
                           'Tout ce qui s’affiche ici est simulé localement.',
                'temps_serveur': _iso(prevent), 'curseur': self.seq,
                'agents': agents, 'taches': taches, 'consignes': list(self.consignes),
                'journal': list(self.journal[-10:]), 'phase': self.phase,
                'info': {'compteurs': self._compteurs(), 'reel': False},
            }

    def _compteurs(self):
        z = {k: 0 for k in ROOMS}
        for t in self.taches.values():
            if t['disparue']:
                z['termine'] = z.get('termine', 0)
                continue
            if t['zone'] in z:
                z[t['zone']] += 1
        return {'zones': z, 'total': sum(z.values()), 'archivees': sum(1 for t in self.taches.values() if t['disparue'])}
