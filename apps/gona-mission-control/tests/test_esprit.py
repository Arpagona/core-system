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

        self.assertIn('id="spirit-n"', head)
        self.assertIn('id="spirit-live"', head)

    def test_official_logo_and_signal_geometry(self):
        from xml.etree import ElementTree as ET
        html = (ROOT / 'web/index.html').read_text()
        # Fragment SVG local du dépôt uniquement, sans DTD ni entrée externe.
        fragment, = re.findall(r'<svg class="spirit-svg".*?</svg>', html, re.S)
        svg = ET.fromstring(fragment)
        self.assertEqual(svg.get('viewBox'), '2 22 252 212')
        logo = svg.find("g[@class='sp-logo']")
        self.assertEqual((logo.get('stroke'), logo.get('fill')), ('white', 'none'))
        self.assertEqual(len(logo.findall('.//circle')), 4)
        self.assertIsNone(svg.find('image'))
        self.assertTrue((ROOT / 'web/logo.png').is_file())
        nodes = {c.attrib['id'][-1]: f"{c.get('cx')} {c.get('cy')}" for c in svg.findall('defs/circle')}
        self.assertEqual(nodes, dict(t='126.5 93', c='126.7 164', l='66 194', r='160.4 144'))
        for edge in ('tc', 'cr', 'tl', 'lc', 'tr'):
            group = next(g for g in svg.iter('g') if 'sp-' + edge in g.get('class', '').split())
            path, = group.findall('path')
            target, = group.findall('use')
            self.assertEqual(path.get('d'), f'M{nodes[edge[0]]}L{nodes[edge[1]]}')
            self.assertEqual(target.get('href'), '#sp-' + edge[1])

    def test_motion_is_cheap_and_reduced_motion_is_static(self):
        css = (ROOT / 'web/spirit.css').read_text()
        self.assertNotRegex(css, r'transition\s*:[^;}]*\ball\b')
        self.assertNotIn('steps(', css)
        frames = re.findall(r'@keyframes\s+([\w-]+)\s*\{((?:[^{}]|\{[^{}]*\})*)\}', css)
        self.assertEqual(len(frames), css.count('@keyframes'))
        self.assertTrue({'sp-breathe', 'sp-run', 'sp-node'} <= set(dict(frames)))
        for name, body in frames:
            self.assertNotRegex(body, r'\b(width|height|top|left|margin|padding)\s*:', name)
            self.assertLessEqual(set(re.findall(r'([\w-]+)\s*:', body)), {'opacity', 'stroke-dashoffset'}, name)
        reduced = css.split('@media (prefers-reduced-motion:reduce){', 1)[1].split('@media', 1)[0]
        self.assertIn('animation:none!important;transition:none!important', reduced)
        self.assertIn('.sp-network path{stroke-dasharray:none', reduced)
        self.assertIn('.sp-network use{opacity:1}', reduced)
        self.assertIn('[data-paused] *{animation-play-state:paused', css)
        self.assertIn('[data-also~=waiting]::after', css)


if __name__ == '__main__':
    unittest.main()
