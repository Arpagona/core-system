"""Bandeau mobile toujours affiché : garde de non-régression sur la feuille de style (le test navigateur est tests/e2e/bandeau_fixe_e2e.mjs)."""
import re
import unittest
from pathlib import Path

CSS = (Path(__file__).resolve().parents[1] / "web" / "alpha.css").read_text(encoding="utf-8")


def bloc_mobile():
    i = CSS.rindex("@media (max-width:1000px){\n  :root{--bar-h")
    return CSS[i:]


class BandeauFixe(unittest.TestCase):
    def test_bandeau_fixe_au_dessus_du_contenu_sous_l_encoche(self):
        b = bloc_mobile()
        self.assertRegex(b, r"\.bar\{position:fixed;top:0;left:0;right:0;z-index:40;")
        self.assertIn("env(safe-area-inset-top", b)

    def test_corps_decale_de_la_hauteur_du_bandeau(self):
        self.assertIn("body{padding-top:var(--bar-h)}", bloc_mobile())

    def test_tiroir_menu_sous_le_bandeau(self):
        self.assertIn(".rail{top:calc(var(--bar-h) + 4px)", bloc_mobile())

    def test_bandeau_mince_et_cible_tactile(self):
        b = bloc_mobile()
        self.assertIn("--bar-h:calc(30px + env(safe-area-inset-top", b)
        # zone tactile étendue : le bouton fait 26 px, la zone cliquable 40 px (8 + 24 + 8, bord compris)
        self.assertRegex(b, r"#nav-toggle::before,\.bar #user-toggle::before\{content:\"\";position:absolute;[^}]*top:-8px;bottom:-8px")

    def test_bureau_non_touche(self):
        # la colonne de droite reste sticky, pleine hauteur, dans la requête ≥ 1001 px
        self.assertRegex(CSS, r"@media \(min-width:1001px\)\{[^@]*?body\.app-on>\.bar\{[^}]*position:sticky;top:0")
        self.assertNotIn("min-width:1001px){\n  :root{--bar-h", CSS)


if __name__ == "__main__":
    unittest.main()
