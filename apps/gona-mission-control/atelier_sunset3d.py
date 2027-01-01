"""Instantané autonome de la villa, sans source externe."""


def demo():
    def heure(minute):
        return f'2027-01-01T17:{minute}:20+01:00'

    def poste(numero, nom, zone, ref, titre, responsable, etat, code, messages,
              blocage=None, resultat=None, avancement=None):
        return {
            'id': numero, 'nom': nom, 'zone': zone,
            'mission': {
                'ref': 'démo/FICT-' + ref, 'titre': titre, 'responsable': responsable,
                'etat': etat, 'etat_code': code, 'maj': heure(41) if messages else None,
                'blocage': blocage, 'resultat': resultat, 'avancement': avancement,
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
              avancement={'faites': 14, 'total': 21, 'unite': 'étapes'}),
        poste('poste-3', 'Poste 3 · Production', 'production', '03', 'Classer les archives du patio',
              'Agent archives', 'Terminé', 'termine', [('Agent archives', 41, 'Classement terminé.')],
              resultat='Résultat disponible · référence fictive démo/FICT-03'),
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
            'nom': 'GONA', 'role': 'Direction · mannequin provisoire', 'envoi': False,
            'note': 'Lecture seule : aucun envoi possible depuis cette vue (V1).',
            'fil': [{'de': 'Thibaud', 'at': heure(40), 'texte': 'Que manque-t-il pour la démonstration ?'},
                    {'de': 'GONA', 'at': heure(41), 'texte': 'Le poste 1 attend encore la pièce jointe.'}],
        },
        'compteurs': {'atoi': 1, 'blocages': 1, 'resultats': 1, 'production': 2},
    }
