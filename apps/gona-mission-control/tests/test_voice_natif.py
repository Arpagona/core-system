"""Verrou : dans l'appli Android, le micro natif (AndroidMic) est préféré à getUserMedia.

Depuis HTTPS (v0.12), la WebView expose getUserMedia mais refuse la capture sans
WebChromeClient.onPermissionRequest : le chemin getUserMedia échoue (« Micro refusé »).
"""
import re
import unittest
from pathlib import Path

VOICE = (Path(__file__).resolve().parent.parent / "web" / "voice.js").read_text(encoding="utf-8")


class VoiceNatifTest(unittest.TestCase):
    def test_natif_des_que_androidmic_existe(self):
        m = re.search(r"const natif = ([^;]+);", VOICE)
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1).strip(), "!!window.AndroidMic")

    def test_natif_ne_depend_pas_de_getusermedia(self):
        ligne = re.search(r"const natif = [^\n]*", VOICE).group(0).split("//")[0]
        self.assertNotIn("getUserMedia", ligne)

    def test_envoi_binaire_vers_transcription(self):
        self.assertIn('"/api/voice/transcribe"', VOICE)
        self.assertIn("atob(", VOICE)


if __name__ == "__main__":
    unittest.main()
