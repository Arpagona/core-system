import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class MarkdownTests(unittest.TestCase):
    def setUp(self):
        self.node = shutil.which('node')
        if not self.node:
            self.skipTest('node indisponible')

    def render(self, text):
        script = ('const m=require(' + json.dumps(str(ROOT / 'web/markdown.js')) + ');'
                  'process.stdout.write(m.renderMarkdown(' + json.dumps(text) + '));')
        return subprocess.check_output([self.node, '-e', script], text=True, timeout=10)

    def test_escapes_html(self):
        out = self.render('<img src=x onerror=alert(1)>')
        self.assertNotIn('<img src=x', out)
        self.assertIn('&lt;img', out)

    def test_markdown_blocks_and_links(self):
        out = self.render('## Titre\n\n- **gras** et `code`\n- [lien](https://example.test/a?b=1)\n\n```\nx < y\n```')
        self.assertIn('<h2>Titre</h2>', out)
        self.assertIn('<ul><li><strong>gras</strong> et <code>code</code></li>', out)
        self.assertIn('href="https://example.test/a?b=1"', out)
        self.assertIn('<pre><code>x &lt; y</code></pre>', out)

    def test_intraword_underscores_are_not_emphasis(self):
        for text in ('/tmp/t2_a.txt et /tmp/t2_c.txt', 'snake_case_name', 'fichiers t2_a.txt, t2_b.txt'):
            out = self.render(text)
            self.assertNotIn('<em>', out)
            self.assertIn(text, out)
        self.assertIn('<em>vrai</em>', self.render('un _vrai_ mot'))
        self.assertIn('<em>vrai</em>', self.render('(_vrai_)'))

    def test_rejects_javascript_links(self):
        out = self.render('[x](javascript:alert(1))')
        self.assertNotIn('href=', out)

    def test_media_path_is_encoded(self):
        out = self.render('MEDIA:/tmp/a&b.png')
        self.assertIn('/api/media?path=', out)
        self.assertIn('%2Ftmp%2Fa%26b.png', out)

    def test_media_image_alt_and_file_pill(self):
        out = self.render('Voici :\n\nMEDIA:~/.hermes/profiles/gpt5/reports/x/a.png\n\nMEDIA:/tmp/rapport.log')
        self.assertIn('class="msg-media"', out)
        self.assertIn('alt="a.png"', out)
        self.assertIn('/api/file?path=%2Ftmp%2Frapport.log', out)
        self.assertIn('📎 rapport.log', out)
        self.assertNotIn('MEDIA:', out)

    def test_audio_lecteur_integre_et_lien_de_secours(self):
        out = self.render('Écoute :\n\nMEDIA:~/.hermes/profiles/gpt5/reports/x/a-b.wav\n\nMEDIA:/tmp/&x.mp3')
        self.assertIn('<audio controls preload="metadata" src="/api/file?inline=1&path=', out)
        self.assertEqual(out.count('<audio '), 2)
        self.assertIn('href="/api/file?path=', out)   # lien de téléchargement conservé
        self.assertIn('📎 a-b.wav', out)
        self.assertNotIn('MEDIA:', out)

    def test_audio_boutons_ryzen_et_noms_clairs(self):
        out = self.render('MEDIA:/home/x/reports/v/A_qwen3_tts.wav\n\nMEDIA:/home/x/reports/v/estelle_travaillee.wav')
        self.assertEqual(out.count('data-ryzen="play"'), 2)
        self.assertEqual(out.count('data-ryzen="stop"'), 2)
        self.assertIn('Lire sur Ryzen', out)
        self.assertIn('A — Qwen3-TTS', out)
        self.assertIn('Estelle travaillée', out)
        self.assertIn('<audio controls', out)   # lecteur local conservé

    def test_tableau_markdown_rendu_et_echappe(self):
        out = self.render('Avant\n| Pièce | Statut |\n|---|---|\n| CV | **prête** |\n| <b>x</b> | à voir |\n\nAprès')
        self.assertIn('<div class="md-table"><table><thead><tr><th>Pièce</th><th>Statut</th></tr></thead>', out)
        self.assertIn('<td><strong>prête</strong></td>', out)
        self.assertIn('&lt;b&gt;x&lt;/b&gt;', out)
        self.assertNotIn('<b>', out)
        self.assertTrue(out.startswith('<p>Avant</p>') and out.endswith('<p>Après</p>'))

    def test_ligne_avec_barre_sans_separateur_reste_un_paragraphe(self):
        out = self.render('a | b\nc | d')
        self.assertNotIn('<table', out)
        self.assertIn('a | b', out)

    def test_adresse_nue_devient_lien_sur_http_seulement(self):
        out = self.render('Voir https://exemple.invalid/doc?a=1&b=2. Puis javascript:alert(1) et [x](https://ok.invalid/p).')
        self.assertIn('<a href="https://exemple.invalid/doc?a=1&amp;b=2" target="_blank" rel="noopener noreferrer">https://exemple.invalid/doc?a=1&amp;b=2</a>.', out)
        self.assertNotIn('href="javascript', out)
        self.assertEqual(out.count('<a '), 2)

    def test_tableau_irregulier_ne_perd_aucune_cellule(self):
        out = self.render('| A | B |\n|---|---|\n| 1 | 2 | CELLULE-EN-PLUS |\n| seul |')
        self.assertIn('CELLULE-EN-PLUS', out)
        self.assertEqual(out.count('<th>'), 3)
        self.assertEqual(out.count('<td>') , 6)

    def test_adresse_nue_adversariale_en_temps_borne(self):
        import time
        for texte in ('https://a.invalid/' + '.' * 60000, 'x https://a.invalid/' + '.,;' * 20000 + 'z', 'https://' * 10000):
            t0 = time.time(); self.render(texte); self.assertLess(time.time() - t0, 3.0)

    def test_mise_en_forme_ne_touche_jamais_un_href_ni_n_imbrique_un_lien(self):
        out = self.render('https://example.com/a**bold**')
        self.assertNotIn('<strong>', out)
        self.assertIn('href="https://example.com/a**bold"', out)
        out = self.render('[voir https://evil.test](https://safe.test)')
        self.assertEqual(out.count('<a '), 1)
        self.assertIn('href="https://safe.test"', out)
        self.assertIn('<strong>gras</strong></a>', self.render('[**gras**](https://ok.invalid)'))


if __name__ == '__main__':
    unittest.main()
