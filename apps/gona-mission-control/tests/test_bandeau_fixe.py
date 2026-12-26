"""Bandeau mobile toujours affiché : garde de non-régression sur la feuille de style (le test navigateur est tests/e2e/bandeau_fixe_e2e.mjs)."""
import re
import unittest
from pathlib import Path

CSS = (Path(__file__).resolve().parents[1] / "web" / "alpha.css").read_text(encoding="utf-8")
JS = (Path(__file__).resolve().parents[1] / "web" / "app.js").read_text(encoding="utf-8")


def bloc_mobile():
    i = CSS.rindex("@media (max-width:1000px){\n  /* Encoche")
    return CSS[i:]


class BandeauFixe(unittest.TestCase):
    def test_bandeau_fixe_au_dessus_du_contenu_sous_l_encoche(self):
        b = bloc_mobile()
        self.assertRegex(b, r"\.bar\{position:fixed;top:0;left:0;right:0;z-index:40;")
        self.assertIn("env(safe-area-inset-top", b)
        self.assertIn("padding:var(--safe-top) 8px 0;", b)   # plus de marge fixe en plus de l'encoche

    def test_corps_decale_de_la_hauteur_du_bandeau(self):
        self.assertIn("body{padding-top:var(--bar-h)}", bloc_mobile())

    def test_tiroir_menu_sous_le_bandeau(self):
        self.assertIn(".rail{top:calc(var(--bar-h) + 4px)", bloc_mobile())

    def test_bandeau_mince_et_cible_tactile(self):
        b = bloc_mobile()
        self.assertIn("--safe-top:env(safe-area-inset-top", b)
        self.assertIn("--bar-h:calc(50px + var(--safe-top))", b)
        # zone tactile étendue : le bouton fait 45 px (05/12, ×1,5), la zone cliquable déborde de 2 px
        self.assertRegex(b, r"#nav-toggle::before,\.bar #user-toggle::before\{content:\"\";position:absolute;[^}]*top:-2px;bottom:-2px")

    def test_appli_android_ne_compte_pas_l_encoche_deux_fois(self):
        # la WebView est déjà décalée par MainActivity : en mode appli (.in-app), l'inset de la feuille de style vaut 0
        self.assertIn("html.in-app{--safe-top:0px}", bloc_mobile())
        self.assertIn('document.documentElement.classList.add("in-app")', JS)
        self.assertIn("AndroidMic", JS.split("\n", 3)[1])

    def test_bouton_menu_plus_gros_et_centre(self):
        b = bloc_mobile()
        self.assertRegex(b, r"#nav-toggle,\.bar #user-toggle\{[^}]*display:inline-flex;align-items:center;justify-content:center;[^}]*height:45px;[^}]*font-size:22px")
        self.assertIn(".bar .brand-logo{width:42px;height:42px", b)
        self.assertIn("font-size:20px;line-height:1", b)

    def test_bureau_non_touche(self):
        # la colonne de droite reste sticky, pleine hauteur, dans la requête ≥ 1001 px
        self.assertRegex(CSS, r"@media \(min-width:1001px\)\{[^@]*?body\.app-on>\.bar\{[^}]*position:sticky;top:0")
        self.assertNotIn("min-width:1001px){\n  /* Encoche", CSS)

    def test_bandeau_blanc_comme_atlas_sans_changer_les_dimensions(self):
        # 06/12 : fond blanc, encre #0f172a, filets #d3d7e0 (valeurs du thème Atlas) ; uniquement des couleurs
        i = CSS.rindex("/* Bandeau blanc (06/12")
        b = CSS[i:]
        self.assertIn("header.bar{background:#fff;color:#0f172a;border-bottom-color:#d3d7e0", b)
        self.assertIn("body.app-on>header.bar{background:#fff;border-left-color:#d3d7e0}", b)
        self.assertIn("header.bar small{color:#526079}", b)
        self.assertIn("body.user-open header.bar .bar-right{background:#fff", b)
        for dimension in ("height:", "width:", "padding", "margin", "position:", "font-size", "top:", "z-index"):
            self.assertNotIn(dimension, b.split("*/", 1)[1].replace("@media (max-width:1000px)", "").replace("box-shadow:0 18px 50px", ""), dimension)
        # l'ancien fond sombre ne s'applique plus au bandeau : le dernier mot est blanc
        self.assertGreater(i, CSS.rindex("background:#0b1226f2"))
        self.assertGreater(i, CSS.rindex("background:#0b1226b3"))


if __name__ == "__main__":
    unittest.main()
