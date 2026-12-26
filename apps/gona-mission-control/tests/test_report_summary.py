"""Tests de « À retenir » : synthèse fidèle, jamais le titre ou la date, contexte de réponse borné."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import report_summary as rs


class ARetenirTests(unittest.TestCase):
    def test_explicit_section_is_preferred_and_keeps_labels(self):
        content = (
            "RAPPORT COMPLET — titre\n\n"
            "## À retenir\n"
            "- Résultat : les trois brouillons sont dans Ymail, aucun envoi.\n"
            "- Impact : Thibaud peut relire puis envoyer lui-même.\n"
            "- Recommandation : vérifier les destinataires avant d’envoyer.\n\n"
            "## Détails\n"
            "Texte technique très long, jamais perdu dans le compte rendu complet.\n"
        )
        ar = rs.a_retenir(content, "Conclusion tronquée qui ne doit pas passer devant.")
        self.assertEqual(ar['source'], 'explicit')
        self.assertEqual([p['label'] for p in ar['points']], ['Résultat', 'Impact', 'Recommandation'])
        self.assertIn('trois brouillons', ar['points'][0]['text'])
        self.assertNotIn('Détails', ar['points'][0]['text'])

    def test_derived_summary_uses_facts_not_title_or_date(self):
        content = (
            "## Bilan du serveur — carte t_00000000 (23/12/2026, 10:56)\n\n"
            "Le serveur est sain : 118 paquets en retard, sauvegarde absente.\n"
            "Le redémarrage est nécessaire après application.\n\n"
            "**Action recommandée**\n"
            "1. Sauvegarder la VM avant toute mise à jour.\n"
            "2. Appliquer les mises à jour puis redémarrer.\n"
        )
        ar = rs.a_retenir(content, conclusion=None)
        texts = ' '.join(p['text'] for p in ar['points'])
        self.assertEqual(ar['source'], 'derive')
        self.assertIn('118 paquets', texts)
        self.assertNotIn('23/12/2026, 10:56', texts)
        self.assertIn('Recommandation', [p['label'] for p in ar['points']])

    def test_truncated_conclusion_does_not_become_broken_summary(self):
        concl = ("Les demandes sont dans les brouillons Ymail avec l’expéditeur Ymail ; "
                 "originaux archivés ; Brouillons ARPAGONA 26 → 23 ; aucun doublon, aucun envoi. La modification de Thibaud est")
        content = (
            "## Brouillons déplacés — carte t_00000001 (23/12/2026, 10:45)\n\n"
            "Les demandes d’avis sont dans les brouillons Ymail et les originaux sont archivés. "
            "Aucun envoi, aucune purge, aucun doublon.\n"
        )
        ar = rs.a_retenir(content, concl)
        self.assertIn('Résultat', [p['label'] for p in ar['points']])
        self.assertNotIn('La modification de Thibaud est', ' '.join(p['text'] for p in ar['points']))
        self.assertIn('Aucun envoi', ' '.join(p['text'] for p in ar['points']))

    def test_recommendation_section_is_attached_with_decision_label(self):
        content = (
            "## Fait\n\n"
            "Les accès sont révoqués et les données conservées.\n\n"
            "- Comptes web restés actifs : à traiter par décision séparée si la règle couvre le web.\n"
        )
        ar = rs.a_retenir(content, "Accès révoqués. Données conservées.")
        labels = [p['label'] for p in ar['points']]
        self.assertEqual(labels[0], 'Résultat')
        self.assertIn('Décision', labels)
        self.assertIn('web', ' '.join(p['text'] for p in ar['points']))

    def test_empty_report_has_no_invented_summary(self):
        self.assertEqual(rs.a_retenir('', ''), {'source': 'none', 'points': []})

    def test_context_contains_reference_summary_and_excerpt_but_stays_bounded(self):
        long = 'Constat détaillé. ' + ('Donnée technique utile. ' * 200)
        report = {'content': '## À retenir\n- Résultat : tout est prêt.\n\n## Détails\n' + long,
                  'conclusion': '', 'a_retenir': {'source': 'explicit',
                                                   'points': [{'label': 'Résultat', 'text': 'tout est prêt.'}]}}
        ctx = rs.context_from_report('kanban:gona:42', 'Rapport de test', '23/12/2026 11:00', report)
        self.assertIn('« Rapport de test »', ctx)
        self.assertIn('réf kanban:gona:42', ctx)
        self.assertIn('À retenir :', ctx)
        self.assertIn('Extrait du compte rendu :', ctx)
        self.assertLess(len(ctx), 2600)


if __name__ == '__main__':
    unittest.main()
