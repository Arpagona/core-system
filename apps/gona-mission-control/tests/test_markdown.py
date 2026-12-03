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


if __name__ == '__main__':
    unittest.main()
