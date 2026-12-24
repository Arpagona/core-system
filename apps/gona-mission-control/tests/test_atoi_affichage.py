"""Règle « À toi » côté compte rendu (serveur) : aucune question ni choix dans un compte rendu, seulement un statut
neutre et le lien vers « À toi ». Données synthétiques, aucun accès réel.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False); _tok.write('fixture-token'); _tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
os.environ.setdefault('GONA_MC_LEGACY_TOKEN_FILE', _tok.name)
import atoi
import qcm
import report_decisions
import server

CARD = 't_0a0a0a0a'
CONTENU = "## Décisions\n- Envoyer le brouillon à Hugo ?\n  - Oui : envoi immédiat.\n  - Non : on garde le brouillon.\n"


class CompteRenduSansQuestion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); root = Path(self.tmp.name)
        self.root = root
        (root / 'qcm' / 'sets').mkdir(parents=True)
        (root / 'reponses').mkdir()
        self.patches = [patch.object(qcm, 'QCM_DIR', root / 'qcm'), patch.object(qcm, 'DECISIONS', root / 'decisions.jsonl'),
                        patch.dict(os.environ, {'GONA_MC_REPONSES_DIR': str(root / 'reponses')})]
        for p in self.patches:
            p.start()
        self.rp = lambda: {'state': 'result', 'content': CONTENU, 'simple': {'result': 'Le brouillon est prêt.', 'question': 'Envoyer le brouillon à Hugo ?'}}

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_la_question_n_est_jamais_rendue_dans_le_compte_rendu(self):
        atoi.demander(CARD, 'Envoyer le brouillon à Hugo ?', origine='rapport', ref='c807f5e158')
        rp = server.with_decisions(self.rp(), CARD)
        self.assertIsNone(rp['simple']['question'])                      # plus de question dans le compte rendu
        self.assertEqual(rp['decisions'], {'open': 0, 'items': [], 'answered': 0,
                                           'atoi': {'texte': 'Une question t’attend dans À toi', 'lien': {'view': 'pdca', 'item': 'qcm'}}})
        self.assertNotIn('Hugo', json.dumps(rp['decisions'], ensure_ascii=False))   # aucun texte de question
        self.assertIn('Envoyer le brouillon à Hugo ?', rp['content'])    # la preuve d'origine reste, jamais affichée par défaut

    def test_question_close_ou_deja_repromise_ne_laisse_aucun_rappel(self):
        atoi.fermer_question(CARD, 'c807f5e158', 'périmée')
        rp = server.with_decisions(self.rp(), CARD)
        self.assertIsNone(rp['simple']['question'])
        self.assertEqual(rp['decisions'], {'open': 0, 'items': [], 'answered': 0, 'atoi': None})

    def test_reponse_donnee_dans_a_toi_comptee_comme_prise(self):
        lot = atoi.demander(CARD, 'Envoyer le brouillon à Hugo ?', origine='rapport', ref='c807f5e158')['lot']
        with patch.object(qcm, '_cli', lambda *a, **k: None), patch.object(qcm, '_helper_triage', lambda *a: None):
            qcm.answer(lot, 'q1', 'oui')
        rp = server.with_decisions(self.rp(), CARD)
        self.assertEqual((rp['decisions']['atoi'], rp['decisions']['answered']), (None, 1))

    def test_le_serveur_importe_threading_et_expose_la_route_atoi(self):
        src = Path(server.__file__).read_text(encoding='utf-8').splitlines()
        self.assertIn('import threading', src)
        lines = [l.strip() for l in src]
        self.assertIn("if u.path == '/api/atoi':", lines)
        i = next(k for k, l in enumerate(src) if 'Thread(target=_atoi_balayage' in l)
        self.assertTrue(any('import threading' in l for l in src[:i]))

    def test_la_reponse_a_une_decision_dans_le_compte_rendu_est_refusee(self):
        with self.assertRaises(report_decisions.DecisionError):
            server.report_answer({'task': CARD, 'key': 'c807f5e158', 'choice': 'oui'})
        self.assertEqual(list((self.root / 'qcm' / 'sets').glob('*.json')), [])


if __name__ == '__main__':
    unittest.main()
