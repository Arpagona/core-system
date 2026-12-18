"""Esprit de GONA (puce de présence) : fichiers servis, contrat de l'en-tête, mouvement sobre."""
import re, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class EspritTests(unittest.TestCase):
    def test_css_is_served_by_both_allowlists_and_linked(self):
        server = (ROOT / 'server.py').read_text()
        self.assertEqual(server.count("'/spirit.css'"), 1)   # liste blanche des routes statiques
        self.assertEqual(server.count("'spirit.css'"), 1)    # liste blanche de la copie versionnée
        self.assertIn('href="spirit.css"', (ROOT / 'web/index.html').read_text())

    def test_chip_lives_in_the_existing_chat_header(self):
        html = (ROOT / 'web/index.html').read_text()
        head = re.search(r'<div class="section-head">(.*?)<span class="live">', html, re.S).group(1)
        self.assertIn('id="spirit"', head)
        self.assertIn('aria-controls="tasks-line"', head)
        self.assertEqual(head.count('<p class="eyebrow">'), 1)                              # aucune rangée ajoutée
        self.assertIn('id="tasks-line" class="tasks-line" hidden', html)                    # rien de permanent sous le chat

    def test_motion_is_cheap_and_reduced_motion_is_static(self):
        css = (ROOT / 'web/spirit.css').read_text()
        self.assertNotRegex(css, r'transition:\s*all')
        self.assertIn('@media (prefers-reduced-motion:reduce)', css)
        for name, body in re.findall(r'@keyframes (sp-[\w-]+)\{(.*?)\}\}?(?=\s*[.@/]|\s*$)', css, re.S):
            self.assertNotRegex(body, r'\b(width|height|top|left|margin|padding)\s*:', name)
        self.assertNotIn('steps(', css)    # jamais de clignotement saccadé


if __name__ == '__main__':
    unittest.main()
