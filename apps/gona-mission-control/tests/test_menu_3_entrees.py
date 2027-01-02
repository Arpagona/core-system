"""Menu : Décisions dans « À toi », Kanban et Stratégie hors du rail."""
import json, re, shutil, subprocess, unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / 'web'
HTML = (WEB / 'index.html').read_text()
APP = (WEB / 'app.js').read_text()
PDCA_UI = (WEB / 'pdca-ui.js').read_text()


def tabs():
    return re.findall(r'<button([^>]*class="tab[^"]*"[^>]*)>([^<]*)', HTML)


class MenuTrois(unittest.TestCase):
    def test_premier_plan_trois_entrees(self):
        main = [re.search(r'data-view="(\w+)"', a).group(1) for a, _ in tabs() if 'tab-main' in a]
        self.assertEqual(main, ['chat', 'pdca', 'compta'])

    def test_second_plan_accessible(self):
        sec = {re.search(r'data-view="(\w+)"', a).group(1) for a, _ in tabs() if 'tab-sec' in a}
        self.assertTrue({'tasks', 'reports', 'relances', 'memoire', 'settings'} <= sec)

    def test_vues_internes_sans_bouton(self):
        nav = HTML.split('<nav id="nav"', 1)[1].split('</nav>', 1)[0]
        for view in ('kanban', 'pilotage'):
            self.assertNotIn(f'data-view="{view}"', nav)
            self.assertIn(f'id="view-{view}"', HTML)
            self.assertIn(f'"{view}"', (WEB / 'navigation.js').read_text())

    def test_decisions_supprime_engagements_intact(self):
        self.assertNotIn('data-view="drafts"', HTML)
        self.assertNotIn('view-drafts', HTML)
        self.assertNotIn('drafts', APP.replace('"reports-badge"', ''))   # plus de loadDrafts ni de vue « drafts »
        self.assertIn('data-view="engagements"', HTML)
        self.assertIn('id="view-engagements"', HTML)

    def test_badges_conserves(self):
        for i in ('reports-badge', 'compta-badge', 'relances-badge', 'nav-badge'):
            self.assertIn('id="%s"' % i, HTML)
        notifs_js = (Path(__file__).resolve().parents[1] / 'web' / 'notifs.js').read_text(encoding='utf-8')
        self.assertIn('nav-badge', notifs_js)   # signal agrégé « Menu » : écrit par notifs.js (état serveur), plus par syncNavBadge
        self.assertNotIn('syncNavBadge', APP)

    def test_questions_ask_dans_a_decider_sans_envoi(self):
        self.assertIn('/api/decisions/decide', PDCA_UI)
        for a in ('accept', 'refuse', 'defer', 'seen'):
            self.assertIn('"%s"' % a, PDCA_UI)
        self.assertIn('confirm(', PDCA_UI)   # chaque action demande confirmation, comme l'ancien onglet
        self.assertNotRegex(PDCA_UI, r'/api/(chat|send|telegram|mail)')   # jamais d'envoi

    @unittest.skipUnless(shutil.which('node'), 'node absent')
    def test_analyse_sortie_ask(self):
        texte = ("1. [decider] Valider le brouillon pour Laura ? (2026-12-08 ; p1.md)\n"
                 "2. [proposition] Question sans date\n"
                 "2 question(s) ouverte(s). Réponds : oui 2 / non 3 ; plus tard N / vu N.\n")
        js = "const U=require(%s);console.log(JSON.stringify([U.parseQuestions(%s),U.parseQuestions('0 question(s) ouverte(s).'),U.parseQuestions('format inconnu')]))" % (
            json.dumps(str(WEB / 'pdca-ui.js')), json.dumps(texte))
        out = subprocess.run(['node', '-e', js], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        a, vide, brut = json.loads(out.stdout)
        self.assertEqual([(q['num'], q['genre'], q['date'], q['fichier']) for q in a['items']],
                         [('1', 'decider', '2026-12-08', 'p1.md'), ('2', 'proposition', '', '')])
        self.assertEqual(a['items'][0]['texte'], 'Valider le brouillon pour Laura ?')
        self.assertEqual(vide, {'items': [], 'brut': ''})
        self.assertEqual(brut['brut'], 'format inconnu')   # format inconnu : rien ne se perd


if __name__ == '__main__':
    unittest.main()
