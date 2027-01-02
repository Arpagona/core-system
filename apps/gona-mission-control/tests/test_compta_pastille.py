"""Pastille Compta : seuls les devis réellement en attente de validation comptent ; un devis validé n'est plus une action attendue,
tout de suite et après rechargement. Banc isolé (base Compta jetable, aucune pièce réelle)."""
import os
import sys
import tempfile
import threading
import time
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False); _tok.write('fixture-token'); _tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
os.environ.setdefault('GONA_MC_LEGACY_TOKEN_FILE', _tok.name)
import notifs
import server
from compta import Compta
from test_compta_vocal import PROFIL_OK


class PastilleCompta(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.c = Compta(Path(self.tmp.name) / 'compta', today=lambda: date(2026, 12, 3), git=False)
        self.c.set_profil('lab3d', PROFIL_OK); self.c.confirmer_profil('lab3d')
        self.c.save_client('lab3d', {'name': 'Martin', 'kind': 'pro', 'address': '1 rue X', 'cp': '16000', 'ville': 'Angoulême'})
        self.old = server.COMPTA; server.COMPTA = self.c

    def tearDown(self):
        server.COMPTA = self.old; self.tmp.cleanup()

    def devis(self, montant=10):
        return self.c.devis_vocal('lab3d', {'client': 'Martin', 'montant': montant, 'prestation': 'x'})['id']

    def compteurs(self):
        return server._n_compta(), self.c.resume()[0]['a_valider_n']

    def test_en_attente_seul_compte(self):
        self.devis()
        self.assertEqual(self.compteurs(), (1, 1))

    def test_valide_seul_ne_compte_plus_mais_reste_listé(self):
        d = self.devis(); self.c.devis_valider('lab3d', d, 'human')
        self.assertEqual(self.compteurs(), (0, 0))                       # menu ET résumé d'entité
        self.assertEqual([x['prep'] for x in self.c.a_valider('lab3d')], ['valide'])   # reste visible : il attend l'envoi

    def test_mixte(self):
        a, b, _ = self.devis(10), self.devis(20), self.devis(30)
        self.c.devis_valider('lab3d', a, 'human')
        self.assertEqual(self.compteurs(), (2, 2))
        self.c.devis_valider('lab3d', b, 'human')
        self.assertEqual(self.compteurs(), (1, 1))

    def test_modifier_un_devis_valide_le_remet_en_attente(self):
        d = self.devis(); self.c.devis_valider('lab3d', d, 'human')
        self.c.devis_corriger('lab3d', d, {'montant': 99}, 'agent')
        self.assertEqual(self.compteurs(), (1, 1))

    def test_envoye_ne_compte_pas(self):
        d = self.devis(); self.c.devis_valider('lab3d', d, 'human'); self.c.devis_statut('lab3d', d, 'envoye', 'human')
        self.assertEqual(self.compteurs(), (0, 0))

    def test_apres_rechargement(self):
        d = self.devis(); self.c.devis_valider('lab3d', d, 'human')
        c2 = Compta(Path(self.tmp.name) / 'compta', today=lambda: date(2026, 12, 3), git=False)   # « redémarrage »
        server.COMPTA = c2
        self.assertEqual((server._n_compta(), c2.resume()[0]['a_valider_n']), (0, 0))

    def test_demo_et_autre_entite_isoles(self):
        self.c.demo_charger('lab3d') if hasattr(self.c, 'demo_charger') else None
        self.assertEqual(self.c.n_a_valider('arpagona'), 0)
        self.devis(); self.assertEqual(self.c.n_a_valider('arpagona'), 0); self.assertEqual(self.c.n_a_valider('lab3d'), 1)


class PastilleCache(unittest.TestCase):
    def test_invalidation_pendant_une_lecture_ne_laisse_pas_de_valeur_perimee(self):
        etat = {'n': 1}
        def source():
            n = etat['n']
            if n == 1 and not etat.get('fait'):
                etat['fait'] = True
                etat['n'] = 0; nf.invalidate()         # le devis est validé pendant que la source lit encore l'ancienne valeur
            return n
        nf = notifs.Notifs(Path(tempfile.mkdtemp()) / 'l.db', lambda: [], {'compta': source})
        self.assertEqual(nf.snapshot('owner')['rub'].get('compta', {}).get('action'), 1)   # lecture périmée renvoyée une fois…
        self.assertEqual(nf.snapshot('owner')['rub'], {})                                  # …mais jamais mémorisée

    def test_validation_apres_cache_chaud_est_vue_aussitot(self):
        etat = {'n': 2}
        nf = notifs.Notifs(Path(tempfile.mkdtemp()) / 'l.db', lambda: [], {'compta': lambda: etat['n']})
        self.assertEqual(nf.snapshot('owner')['rub']['compta']['action'], 2)
        etat['n'] = 0; nf.invalidate()
        self.assertEqual(nf.snapshot('owner')['rub'], {})

    def test_invalidation_reveille_les_flux(self):
        nf = notifs.Notifs(Path(tempfile.mkdtemp()) / 'l.db', lambda: [], {})
        t0 = time.time(); fini = []
        th = threading.Thread(target=lambda: (nf.wait_change('owner', 10), fini.append(time.time() - t0))); th.start()
        time.sleep(0.3); nf.invalidate(); th.join(3)
        self.assertTrue(fini and fini[0] < 2, fini)


if __name__ == '__main__':
    unittest.main()
