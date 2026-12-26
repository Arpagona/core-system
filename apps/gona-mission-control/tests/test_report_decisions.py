import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import report_decisions as rd

TIKTOK = """TIKTOK ARPAGONA — BOUCLES D'ATTENTION (17/12/2026)
Décision (hypothèse pré-enregistrée) : B gagne si rétention à 50 % et complétion > A.

❓ DÉCISIONS (recommandation : oui aux trois)
1. Tester A/B sur le concept IA en panel privé adulte ?
2. Adopter la grille comme standard de montage TikTok ARPAGONA ?
3. Mesurer la compréhension par mini-quiz hors TikTok ?

LIMITES : pas d'accès aux analytics privées.
"""


class Recorder:
    def __init__(self, fail=False):
        self.comments, self.journal_rows, self.fail = [], [], fail

    def comment(self, board, task, text):
        if self.fail:
            raise RuntimeError('refusé')
        self.comments.append((board, task, text))

    def journal(self, rec):
        self.journal_rows.append(rec)


class ParseTests(unittest.TestCase):
    def test_tiktok_trois_questions_oui_recommande(self):
        got = rd.parse(TIKTOK)
        self.assertEqual([g['n'] for g in got], [1, 2, 3])
        self.assertTrue(all(g['closed'] and g['reco'] == 'oui' for g in got))
        self.assertTrue(got[0]['question'].startswith('Tester A/B'))

    def test_rapport_texte_sans_titre_de_decision_reste_texte(self):
        txt = "Synthèse\nPourquoi le ressort monte-t-il ? Parce que l'illusion trompe.\nQuestion de style ?\nFin."
        self.assertEqual(rd.parse(txt), [])

    def test_decision_aucune_nest_pas_une_question(self):
        self.assertEqual(rd.parse("❓ Décision : aucune.\n\nAnnexe : reports/x.md"), [])
        self.assertEqual(rd.parse("**Décision attendue :** aucune."), [])

    def test_question_dans_un_bloc_de_code_ou_un_tableau_ignoree(self):
        self.assertEqual(rd.parse("```\n❓ Décisions\n1. Vraiment ?\n```"), [])
        self.assertEqual(rd.parse("| # | Question | Où ça sert |\n|---|---|---|\n| 1 | Quoi ? | là |"), [])

    def test_inline_aucune_puis_question(self):
        got = rd.parse("❓ Décision : aucune bloquante. Veux-tu que je prépare une miniature ? Recommandation : non, merci.")
        self.assertEqual(len(got), 1)
        self.assertTrue(got[0]['question'].startswith('Veux-tu'))
        self.assertEqual(got[0]['reco'], 'non')

    def test_titre_est_la_question(self):
        got = rd.parse("❓ Feu vert pour ce test de comparaison ? (recommandé : oui)\n\nAnnexe : x")
        self.assertEqual([g['question'] for g in got], ['Feu vert pour ce test de comparaison ?'])
        self.assertEqual(got[0]['reco'], 'oui')

    def test_question_ouverte_ou_choix_sans_boutons_oui_non(self):
        got = rd.parse("## ❓ Décision\n1. Quel format choisir pour la série ?\n2. Garder A ou B ?\n3. Garder le plan ?")
        self.assertEqual([g['closed'] for g in got], [False, False, True])

    def test_ligne_sans_point_dinterrogation_ignoree(self):
        got = rd.parse("## ❓ Décisions (dans À toi)\n1. Vague 2 : déposer Externatic.\n3. Accord pour une note : oui ou non.\n\n## Prochaine action\nRéponds ?")
        self.assertEqual(len(got), 1)
        self.assertIn('oui ou non', got[0]['question'])

    def test_contexte_long_garde_la_derniere_phrase(self):
        long = "- **Affichage non vérifié.** " + "L'interface demande un jeton que je n'ai pas. " * 5 + "Peux-tu confirmer l'affichage sur ton téléphone ?"
        got = rd.parse("## ❓ Décision\n" + long)
        self.assertEqual(got[0]['question'], "Peux-tu confirmer l'affichage sur ton téléphone ?")

    def test_cle_stable_et_dedoublonnage(self):
        a = rd.parse("❓ Décisions\n1. Publier le Short ?\n2. Publier le Short ? (reco : oui)")
        self.assertEqual(len(a), 1)
        self.assertEqual(rd.key_of('Publier le Short ?'), rd.key_of('Publier le  short ? (recommandé : oui)'))

    def test_max_items(self):
        txt = "❓ Décisions\n" + "\n".join('%d. Question %s numéro %d ?' % (i, chr(97 + i), i) for i in range(12))
        self.assertLessEqual(len(rd.parse(txt)), rd.MAX_ITEMS)


class AnswerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = rd.Store(Path(self.tmp.name) / 'reponses')
        self.rec = Recorder()
        self.items = rd.parse(TIKTOK)

    def tearDown(self):
        self.tmp.cleanup()

    def ans(self, key, choice, text='', **kw):
        return rd.answer('t_f913dc1e', 'gona', TIKTOK, key, choice, text, self.store, kw.pop('comment', self.rec.comment),
                         self.rec.journal, **kw)

    def test_oui_transmis_note_et_persiste(self):
        r = self.ans(self.items[0]['key'], 'oui')
        self.assertTrue(r['ok'] and not r['duplicate'])
        self.assertEqual(len(self.rec.comments), 1)
        board, task, body = self.rec.comments[0]
        self.assertEqual((board, task), ('gona', 't_f913dc1e'))
        self.assertIn('OUI', body)
        self.assertIn('aucune réexécution', body)
        self.assertEqual(self.rec.journal_rows[0]['type'], 'report-decision')
        view = rd.build('t_f913dc1e', TIKTOK, self.store)
        self.assertEqual(view['open'], 2)
        self.assertEqual(view['items'][0]['answer']['choice'], 'oui')

    def test_meme_reponse_rejouee_est_un_doublon_sans_effet(self):
        k = self.items[1]['key']
        self.ans(k, 'non')
        r = self.ans(k, 'non')
        self.assertTrue(r['duplicate'])
        self.assertEqual(len(self.rec.comments), 1)

    def test_correction_pose_un_nouveau_commentaire(self):
        k = self.items[1]['key']
        self.ans(k, 'non')
        self.ans(k, 'oui')
        self.assertEqual(len(self.rec.comments), 2)
        self.assertIn('remplace', self.rec.comments[1][2])
        self.assertEqual(rd.build('t_f913dc1e', TIKTOK, self.store)['items'][1]['answer']['choice'], 'oui')

    def test_echec_du_commentaire_ne_memorise_rien(self):
        with self.assertRaises(RuntimeError):
            self.ans(self.items[0]['key'], 'oui', comment=Recorder(fail=True).comment)
        self.assertEqual(rd.build('t_f913dc1e', TIKTOK, self.store)['open'], 3)

    def test_texte_libre_obligatoire_et_borne(self):
        k = self.items[2]['key']
        with self.assertRaises(rd.DecisionError):
            self.ans(k, 'libre', '  ')
        with self.assertRaises(rd.DecisionError):
            self.ans(k, 'libre', 'x' * 2001)
        self.ans(k, 'libre', 'Oui, mais avec 5 questions.')
        a = rd.build('t_f913dc1e', TIKTOK, self.store)['items'][2]['answer']
        self.assertEqual((a['choice'], a['text']), ('libre', 'Oui, mais avec 5 questions.'))

    def test_cle_inconnue_ou_choix_invalide_refuses(self):
        for key, ch in (('0123456789', 'oui'), (self.items[0]['key'], 'peut-etre'), ('zz', 'oui')):
            with self.assertRaises(rd.DecisionError):
                self.ans(key, ch)
        self.assertEqual(self.rec.comments, [])

    def test_question_ouverte_refuse_oui_non(self):
        txt = "❓ Décision\n1. Quel nom pour la série ?"
        k = rd.parse(txt)[0]['key']
        with self.assertRaises(rd.DecisionError):
            rd.answer('t_f913dc1e', 'gona', txt, k, 'oui', '', self.store, self.rec.comment, self.rec.journal)

    def test_note_libre_idempotente(self):
        r = rd.note('t_f913dc1e', 'gona', 'Ajoute le sujet IA en premier.', self.store, self.rec.comment, self.rec.journal)
        self.assertFalse(r['duplicate'])
        r = rd.note('t_f913dc1e', 'gona', 'Ajoute le sujet IA en premier.', self.store, self.rec.comment, self.rec.journal)
        self.assertTrue(r['duplicate'])
        self.assertEqual(len(self.rec.comments), 1)
        self.assertEqual(rd.build('t_f913dc1e', TIKTOK, self.store)['notes'][0]['text'], 'Ajoute le sujet IA en premier.')

    def test_seed_reprend_les_trois_oui_sans_ecriture_externe(self):
        n = rd.seed('t_f913dc1e', 'gona', TIKTOK, self.store, 'oui', 'acquis:ton message du 17/12 18:48', '2026-12-17T18:48:00')
        self.assertEqual(n, 3)
        self.assertEqual(self.rec.comments, [])
        view = rd.build('t_f913dc1e', TIKTOK, self.store)
        self.assertEqual(view['open'], 0)
        self.assertTrue(all(i['answer']['choice'] == 'oui' for i in view['items']))
        # rejouer ne change rien
        rd.seed('t_f913dc1e', 'gona', TIKTOK, self.store, 'non', 'x', 'y')
        self.assertTrue(all(i['answer']['choice'] == 'oui' for i in rd.build('t_f913dc1e', TIKTOK, self.store)['items']))

    def test_persistance_entre_deux_instances(self):
        self.ans(self.items[0]['key'], 'non')
        other = rd.Store(self.store.root)
        self.assertEqual(rd.build('t_f913dc1e', TIKTOK, other)['items'][0]['answer']['choice'], 'non')
        self.assertEqual(json.loads((self.store.root / 't_f913dc1e.json').read_text())['board'], 'gona')


class DedoublonnageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = rd.Store(Path(self.tmp.name))
        self.rec = Recorder()
        self.txt = "❓ Décisions\n1. Lancer le test à 915 € max le 11/01/2027 ? Reco : oui.\n2. LAB3D en franchise de TVA ?"

    def tearDown(self):
        self.tmp.cleanup()

    def test_deja_tranche_dans_a_toi_s_affiche_repondu(self):
        els = [{'question': 'Lancer le test à 915 € max le 11/01/2027, sur Meta et Google ?', 'label': 'Oui', 'ts': '2026-12-17T15:40:00'}]
        v = rd.build('t_9edf38e8', self.txt, self.store, elsewhere=els)
        self.assertEqual(v['items'][0]['answer']['source'], 'a-toi')
        self.assertEqual(v['items'][0]['answer']['choice'], 'oui')
        self.assertIsNone(v['items'][1]['answer'])
        self.assertEqual(v['open'], 1)

    def test_question_ouverte_dans_a_toi_est_reportee_dans_le_lot(self):
        pending = [{'set': 'pub', 'id': 'tva', 'question': 'LAB3D est-il bien en franchise de TVA ?', 'titre': 'Pub',
                    'choices': [{'id': 'franchise', 'label': 'Oui, en franchise'}, {'id': 'oui', 'label': 'Oui'},
                                {'id': 'non', 'label': 'Non'}]}]
        v = rd.build('t_9edf38e8', self.txt, self.store, pending=pending)
        self.assertEqual(v['items'][1]['where']['item'], 'tva')
        calls = []
        k = v['items'][1]['key']
        r = rd.answer('t_9edf38e8', 'gona', self.txt, k, 'non', '', self.store, self.rec.comment, self.rec.journal,
                      pending=pending, qcm_answer=lambda *a: calls.append(a))
        self.assertTrue(r['routed'])
        self.assertEqual(calls, [('pub', 'tva', 'non', None)])
        self.assertEqual(self.rec.comments, [])      # le lot À toi pose lui-même son commentaire : pas de doublon
        self.assertEqual(self.rec.journal_rows, [])

    def test_questions_differentes_ne_sont_pas_confondues(self):
        els = [{'question': 'Quel budget publicitaire mensuel prévoir pour LinkedIn ?', 'label': '300 €', 'ts': ''}]
        v = rd.build('t_9edf38e8', self.txt, self.store, elsewhere=els)
        self.assertEqual(v['open'], 2)

    def test_gate_ask_masque_si_deja_repondu_dans_la_fiche(self):
        rd.answer('t_9edf38e8', 'gona', self.txt, rd.parse(self.txt)[1]['key'], 'oui', '', self.store, self.rec.comment, self.rec.journal)
        qs = rd.answered_questions(self.store)
        self.assertEqual(len(qs), 1)
        self.assertGreaterEqual(rd.similar('LAB3D en franchise de TVA ?', qs[0]), 0.8)


if __name__ == '__main__':
    unittest.main()
