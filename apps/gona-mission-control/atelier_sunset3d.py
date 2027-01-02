"""Instantanés de la villa : démo autonome et projection du Kanban expurgé."""


def demo():
    def heure(minute):
        return f'2027-01-01T17:{minute}:20+01:00'

    def poste(numero, nom, zone, ref, titre, responsable, etat, code, messages,
              blocage=None, resultat=None, avancement=None, prochaine=None, preuve=None):
        return {
            'id': numero, 'nom': nom, 'zone': zone,
            'mission': {
                'ref': 'démo/FICT-' + ref, 'titre': titre, 'responsable': responsable,
                'etat': etat, 'etat_code': code, 'maj': heure(41) if messages else None,
                'blocage': blocage, 'resultat': resultat, 'avancement': avancement,
                'prochaine_etape': prochaine, 'preuve': preuve,
                'echange': [{'auteur': auteur, 'at': heure(minute), 'texte': texte}
                            for auteur, minute, texte in messages],
            },
        }

    postes = [
        poste('reception', 'Réception', 'reception', '01', "Valider le message d'accueil",
              'Thibaud', 'À toi', 'a_toi',
              [('GONA', 38, 'Je propose « Bienvenue au patio ».'), ('Thibaud', 40, 'Je relis la formule.')]),
        poste('poste-1', 'Poste 1 · Production', 'production', '02', 'Préparer la démonstration Sunset',
              'Agent rétro · Production', 'Bloqué', 'bloque',
              [('GONA', 39, 'La preuve est-elle jointe ?'), ('Agent rétro', 41, 'La pièce manque au dossier.')],
              blocage={'categorie': 'technique', 'cause': 'Pièce jointe absente',
                       'detail': "La preuve demandée n'est pas rattachée à la mission.",
                       'action': 'Rattacher la pièce jointe au dossier, puis relancer la vérification.'}),
        poste('poste-2', 'Poste 2 · Production', 'production', '04', 'Vérifier la liste des livrables',
              'Agent inventaire', 'En cours', 'en_cours', [('Agent inventaire', 40, 'Sept étapes restent à vérifier.')],
              avancement={'faites': 14, 'total': 21, 'unite': 'étapes'},
              prochaine='Vérifier les 7 fiches restantes', preuve={'at': heure(40), 'etape': 14}),
        poste('poste-3', 'Poste 3 · Production', 'production', '03', 'Classer les archives du patio',
              'Agent archives', 'Terminé', 'termine', [('Agent archives', 41, 'Classement terminé.')],
              resultat='Résultat disponible · référence fictive démo/FICT-03',
              preuve={'at': heure(41), 'etape': None}),
        poste('poste-4', 'Poste 4 · Production', 'production', '05', 'Relire la fiche de synthèse',
              'Agent relecture', 'En cours', 'en_cours', [('Agent relecture', 40, 'Je poursuis la relecture.')],
              avancement={'faites': 5, 'total': 9, 'unite': 'points'}),
        poste('technique', 'Local technique', 'technique', '06', "Relever l'ambiance du local technique",
              'Agent technique', 'Inconnu', 'inconnu', []),
    ]
    return {
        'ok': True, 'fictif': True, 'monde': 'demo', 'board': 'demo',
        'titre': 'Sunset Headquarters — démo fictive',
        'avertissement': "Données fictives. Hermès/Kanban reste la référence ; aucune donnée réelle n'est lue en V1.",
        'temps': '2027-01-01T17:42:00+01:00', 'seuil': 180, 'postes': postes,
        'gona': {
            'nom': 'GONA', 'role': 'Direction · directrice 3D originale', 'envoi': False,
            'note': 'Lecture seule : aucun envoi possible depuis cette vue (V1).',
            'fil': [{'de': 'Thibaud', 'at': heure(40), 'texte': 'Que manque-t-il pour la démonstration ?'},
                    {'de': 'GONA', 'at': heure(41), 'texte': 'Le poste 1 attend encore la pièce jointe.'}],
        },
        'compteurs': {'atoi': 1, 'blocages': 1, 'resultats': 1, 'production': 2},
        'hors_scene': [],
    }


def demo_agents():
    """Scénario synthétique d'agents actifs (démo uniquement). Aucune base lue."""
    return {
        'ok': True, 'monde': 'demo', 'fictif': True, 'board': 'demo', 'seuil': 180,
        'temps': '2027-01-01T17:42:00+01:00', 'total': 3, 'tronque': 0,
        'agents': [
            {'id': 'demo:1', 'source': 'worker', 'run': 1, 'nom': 'DeepSeek',
             'modele_observe': True, 'modele_source': 'session', 'modele_id': 'deepseek-v4.1-flash',
             'modele_demande': 'DeepSeek', 'poste': 'poste-2',
             'mission': {'ref': 'démo/FICT-04', 'carte': 'demo-4', 'titre': 'Vérifier la liste des livrables'},
             'activite': {'at': '2027-01-01T17:41:58+01:00', 'genre': 'appel_modele', 'age_s': 2},
             'debut': '2027-01-01T17:20:00+01:00', 'blocage': None,
             'progression': {'faites': 14, 'total': 21, 'pct': 67, 'unite': 'étapes'}, 'etat': 'En cours'},
            {'id': 'demo:3', 'source': 'worker', 'run': 2, 'nom': 'Modèle non observé',
             'modele_observe': False, 'modele_source': None, 'modele_id': None,
             'modele_demande': 'DeepSeek', 'poste': 'poste-1',
             'mission': {'ref': 'démo/FICT-02', 'carte': 'demo-2', 'titre': 'Préparer la démonstration Sunset'},
             'activite': {'at': '2027-01-01T17:41:40+01:00', 'genre': 'battement', 'age_s': 20},
             'debut': '2027-01-01T17:10:00+01:00',
             'blocage': {'cause': 'Pièce jointe absente', 'categorie': 'technique'},
             'progression': None, 'etat': 'Bloqué'},
            {'id': 'demo:2', 'source': 'cli', 'run': None, 'nom': 'Astra',
             'modele_observe': True, 'modele_source': 'ligne_de_commande', 'modele_id': 'gpt-6.3-astra',
             'modele_demande': 'Astra', 'poste': None,
             'mission': None,
             'activite': {'at': '2027-01-01T17:42:00+01:00', 'genre': 'processus', 'age_s': 0},
             'debut': None, 'blocage': None, 'progression': None, 'etat': None},
        ],
    }


_ETATS = {
    'reception': ('recu', 'Reçu'), 'atoi': ('a_toi', 'À toi'),
    'production': ('en_cours', 'En cours'), 'termine': ('termine', 'Terminé'),
    'reporte': ('reporte', 'Reporté'), 'exception': ('exception', 'À contrôler'),
}


def _preuve(t):
    """Dernière preuve déposée sur la carte : date et numéro d'étape, jamais le texte libre."""
    p = t.get('preuve')
    if not isinstance(p, dict) or not isinstance(p.get('at'), str) or not p['at']:
        return None
    etape = p.get('etape')
    return dict(at=p['at'], etape=etape if type(etape) is int and etape > 0 else None)


def _mission(t):
    if t is None:
        return dict(ref=None, titre='Aucune mission dans cette zone', responsable='Non renseigné',
                    etat='Libre', etat_code='libre', maj=None, blocage=None, resultat=None,
                    avancement=None, echange=[], prochaine_etape=None, preuve=None)

    code, etat = _ETATS.get(t['zone'], ('inconnu', 'Inconnu'))
    blocage = None
    if t['bloque']:
        if t['zone'] in ('production', 'reporte'):
            code, etat = 'bloque', 'Bloqué'
        blocage = dict(categorie=t.get('categorie') or 'autre', cause=t.get('motif') or '')

    avancement = None
    faites, total = t.get('faites'), t.get('total')
    if type(faites) is int and faites >= 0:
        avancement = dict(faites=faites, total=total if type(total) is int and total >= faites else None,
                          unite=t.get('unite') or 'étapes')

    suite = t.get('suite')
    return dict(ref=t['key'], titre=t['titre'], responsable=t.get('agent') or 'Non renseigné',
                etat=etat, etat_code=code, maj=t.get('signal') or t.get('fin_run') or t.get('debut') or None,
                blocage=blocage, resultat='Résultat disponible' if t['resultat'] else None,
                avancement=avancement,
                prochaine_etape=suite.strip()[:180] if isinstance(suite, str) and suite.strip() else None,
                preuve=_preuve(t), echange=[
                    dict(auteur=t.get('agent') or 'Kanban', at=j['at'], texte=j['texte'])
                    for j in (t.get('journal') or [])[-4:]])


def depuis_reel(snap):
    """Réserver les postes par priorité sans modifier l'instantané ni exposer ses champs internes.

    Les postes, les filtres et les quatre compteurs lisent le même état (_mission) :
    une tâche zone=production bloquée est bloquée partout, jamais comptée en production.
    Les tâches hors des six postes sont rendues consultables dans « hors_scene ».
    """
    taches = snap['taches']
    missions = [_mission(t) for t in taches]
    codes = [m['etat_code'] for m in missions]
    pris = set()
    affectations = {}
    for poste, critere in (
        ('reception', lambda c: c == 'recu'),
        ('poste-1', lambda c: c == 'bloque'),
        ('poste-3', lambda c: c == 'termine'),
        ('poste-2', lambda c: c == 'en_cours'),
        ('technique', lambda c: c in ('exception', 'reporte')),
        ('poste-4', lambda c: c != 'termine'),
    ):
        for i, code in enumerate(codes):
            if i not in pris and critere(code):
                affectations[poste] = i
                pris.add(i)
                break

    postes = []
    for ident, nom in (('reception', 'Réception'), ('poste-1', 'Poste 1 · Production'),
                       ('poste-2', 'Poste 2 · Production'), ('poste-3', 'Poste 3 · Production'),
                       ('poste-4', 'Poste 4 · Production'), ('technique', 'Local technique')):
        i = affectations.get(ident)
        t = taches[i] if i is not None else None
        postes.append(dict(id=ident, nom=nom, zone=t['zone'] if t else 'libre',
                           mission=missions[i] if i is not None else _mission(None)))

    # Hors scène : la même fiche que sur un poste (cause, preuve datée, prochaine étape),
    # sans position dans la villa. La comparaison « depuis la dernière visite » lit la même référence.
    hors_scene = [dict(missions[i]) for i in range(len(missions)) if i not in pris]
    return dict(
        ok=True, fictif=False, monde='reel', board=snap['board'], temps=snap['temps'], seuil=snap['seuil'],
        titre='Sunset Headquarters — source réelle',
        avertissement='Lecture Kanban réelle en lecture seule. Aucune donnée publiée par cette vue.',
        postes=postes,
        gona=dict(nom='GONA', role='Direction · directrice 3D originale', envoi=False, fil=[],
                  note="Source réelle en lecture seule : la conversation s'ouvre dans Mission Control, bouton Parler à GONA."),
        hors_scene=hors_scene,
        compteurs=dict(atoi=codes.count('a_toi'), blocages=codes.count('bloque'),
                       resultats=codes.count('termine'), production=codes.count('en_cours')))
