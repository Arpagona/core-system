"""Menu ＋ du composeur : garde statique (le test navigateur est tests/e2e/menu_saisie_e2e.mjs)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
CSS = (ROOT / "web" / "alpha.css").read_text(encoding="utf-8")
JS = (ROOT / "web" / "composer-menu.js").read_text(encoding="utf-8")
SERVER = (ROOT / "server.py").read_text(encoding="utf-8")
ORIGINAUX = ["stop", "voicecancel", "filepick", "attachbtn", "modelbtn", "speakerbtn", "livebtn", "livefast", "voicebtn", "send"]


def menu_html():
    m = re.search(r'<div id="composer-menu"[^>]*>(.*?)</div></span>', HTML, re.S)
    assert m, "menu absent"
    return m.group(1)


class MenuSaisie(unittest.TestCase):
    def test_chaque_bouton_d_origine_existe_une_seule_fois(self):
        for i in ORIGINAUX:
            self.assertEqual(len(re.findall(r'id="%s"' % i, HTML)), 1, i)

    def test_actions_secondaires_rangees_dans_le_menu(self):
        m = menu_html()
        for i in ("attachbtn", "modelbtn", "speakerbtn", "livefast"):
            self.assertIn('id="%s"' % i, m)

    def test_essentiel_reste_visible_hors_menu(self):
        m = menu_html()
        for i in ("send", "voicebtn", "livebtn", "stop", "voicecancel", "morebtn"):
            self.assertNotIn('id="%s"' % i, m)

    def test_bouton_plus_accessible(self):
        for attr in ('aria-haspopup="true"', 'aria-expanded="false"', 'aria-controls="composer-menu"', 'aria-label='):
            self.assertIn(attr, re.search(r'<button id="morebtn"[^>]*>', HTML).group(0))
        self.assertRegex(HTML, r'<div id="composer-menu"[^>]*\bhidden\b')

    def test_script_charge_et_servi(self):
        self.assertIn('<script src="composer-menu.js"></script>', HTML)
        self.assertEqual(SERVER.count("composer-menu.js"), 2)

    def test_fermetures_et_clavier(self):
        for k in ("Escape", "pointerdown", "ArrowDown", "ArrowUp", "aria-expanded"):
            self.assertIn(k, JS)

    def test_live_js_non_touche_par_le_menu(self):
        # le menu ne référence jamais le Live : livebtn reste hors menu et live.js ignore composer-menu
        self.assertNotIn("composer-menu", (ROOT / "web" / "live.js").read_text(encoding="utf-8"))
        self.assertNotIn("livebtn", JS)

    def test_cibles_tactiles_mobile(self):
        self.assertRegex(CSS, r"@media \(max-width:720px\)\{\s*\.composer-actions #morebtn\{height:56px")
        self.assertIn("#composer-menu>.btn{min-height:48px", CSS)

    def test_saisie_une_ligne_micro_et_envoi_circulaires(self):
        bloc = CSS[CSS.rindex("/* Saisie : une pilule"):]
        self.assertIn("#view-chat #text:placeholder-shown{text-align:center}", bloc)
        self.assertIn("#view-chat #voicebtn:not([hidden])", bloc)
        self.assertRegex(bloc, r"#view-chat #send:not\(:disabled\)\{display:inline-flex\}")
        self.assertRegex(bloc, r"#chat-form:has\(#send:not\(:disabled\)\) #voicebtn[^{]*\{display:none!important\}")
        self.assertIn("border-radius:50%", bloc)


if __name__ == "__main__":
    unittest.main()
