"""Salle technique B70 — sonde réelle en lecture seule : tests sur arborescences factices.

Aucune lecture du vrai /sys ni /proc : chaque test construit une fausse carte (sysfs + proc),
puis vérifie les mesures, les seuils, les états (actif / chargé / arrêté / inconnu) et
l'honnêteté des cas manquants (aucune valeur inventée).
"""
import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import atelier_b70 as b70  # noqa: E402

SLOT = '0000:03:00.0'
CARD = 'card1'


def carte_factice(root, slot=SLOT, pci_id='8086:E223', pilote='xe', card=CARD,
                  temp_pkg=70000, temp_vram=74000, crit_pkg=100000, fan=2400, freq=2500,
                  vram_totale_gio=32, avec_fan=True, avec_temp=True):
    """Arborescence sysfs minimale, identique dans sa forme à celle du Ryzen (pilote xe)."""
    sysfs = Path(root) / 'sys'
    dev = sysfs / 'class' / 'drm' / card / 'device'
    dev.mkdir(parents=True, exist_ok=True)
    (dev / 'uevent').write_text('DRIVER=%s\nPCI_CLASS=30000\nPCI_ID=%s\nPCI_SLOT_NAME=%s\n'
                                % (pilote, pci_id, slot))
    if pilote:
        drv = sysfs / 'bus' / 'pci' / 'drivers' / pilote
        drv.mkdir(parents=True, exist_ok=True)
        (dev / 'driver').symlink_to(drv)
    hw = dev / 'hwmon' / 'hwmon7'
    hw.mkdir(parents=True, exist_ok=True)
    if avec_temp:
        (hw / 'temp2_label').write_text('pkg\n')
        (hw / 'temp2_input').write_text('%d\n' % temp_pkg)
        (hw / 'temp2_crit').write_text('%d\n' % crit_pkg)
        (hw / 'temp3_label').write_text('vram\n')
        (hw / 'temp3_input').write_text('%d\n' % temp_vram)
        (hw / 'temp3_crit').write_text('105000\n')
    if avec_fan:
        (hw / 'fan1_input').write_text('%d\n' % fan)
    fq = dev / 'tile0' / 'gt0' / 'freq0'
    fq.mkdir(parents=True, exist_ok=True)
    (fq / 'act_freq').write_text('%d\n' % freq)
    res = sysfs / 'bus' / 'pci' / 'devices' / slot
    res.mkdir(parents=True, exist_ok=True)
    # même disposition que le fichier resource réel : 6 BAR + ROM, puis fenêtres de pont (ignorées)
    lignes = ['0x0000002600000000 0x0000002600ffffff 0x14220c',
              '0x0000000000000000 0x0000000000000000 0x0',
              '0x0000001000000000 0x%016x 0x14220c' % (0x1000000000 + (vram_totale_gio << 30) - 1),
              '0x0000000000000000 0x0000000000000000 0x0',
              '0x0000000000000000 0x0000000000000000 0x0',
              '0x0000000000000000 0x0000000000000000 0x0',
              '0x00000000f6400000 0x00000000f65fffff 0x46200',
              # fenêtre de pont volontairement plus grande : ne doit jamais passer pour la VRAM
              '0x0000001800000000 0x000003ffffffffff 0x14220c']
    (res / 'resource').write_text('\n'.join(lignes) + '\n')
    return sysfs


def client_factice(root, pid, comm, vram_kib, cycles, total, slot=SLOT, fd='4'):
    proc = Path(root) / 'proc'
    p = proc / pid
    (p / 'fdinfo').mkdir(parents=True, exist_ok=True)
    (p / 'comm').write_text(comm + '\n')
    lignes = ['pos:\t0', 'flags:\t02100002', 'drm-driver:\txe', 'drm-client-id:\t1',
              'drm-pdev:\t%s' % slot]
    if vram_kib is not None:
        lignes.append('drm-total-vram0:\t%d KiB' % vram_kib)
    for eng, val in (cycles or {}).items():
        lignes.append('drm-cycles-%s:\t%d' % (eng, val))
        lignes.append('drm-total-cycles-%s:\t%d' % (eng, total))
    (p / 'fdinfo' / fd).write_text('\n'.join(lignes) + '\n')
    return proc


def infos(dispo=True, en_cours=0, attente=0, eveille=True, modele='qwen3.8-27b-exl3',
          modeles=None, terminees=10, raison=None):
    return {'disponible': dispo, 'raison': raison, 'url': 'http://127.0.0.1:8022',
            'requetes_en_cours': en_cours if dispo else None,
            'requetes_en_attente': attente if dispo else None,
            'moteur_eveille': eveille if dispo else None,
            'modele': modele if dispo else None,
            'modeles': modeles if modeles is not None else ([modele] if dispo else []),
            'requetes_terminees': terminees if dispo else None}


def faux_fetch(resultat):
    return lambda cfg: dict(resultat)


class B70Sonde(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def cfg(self, **kw):
        sysfs = kw.pop('sysfs', self.root / 'sys')
        proc = kw.pop('proc', self.root / 'proc')
        return b70.Config(sysfs=sysfs, proc=proc, vllm_url='http://127.0.0.1:9', ttl=0, timeout=0.05)

    # -- cas nominal --------------------------------------------------------------------------------
    def test_releve_complet_actif(self):
        carte_factice(self.root)
        client_factice(self.root, '12619', 'VLLM::EngineCor', 30937228, {'ccs': 1000, 'bcs': 1000}, 100000)
        client_factice(self.root, '9698', 'Xwayland', 0, {'ccs': 0}, 100000)
        s = b70.Sonde(self.cfg())
        r1 = s.mesurer(maintenant=1000.0, fetch=faux_fetch(infos(en_cours=2, attente=1)))
        self.assertTrue(r1['disponible'])
        self.assertEqual(r1['gpu']['id_pci'], '8086:e223')
        self.assertEqual(r1['gpu']['pilote'], 'xe')
        self.assertEqual(r1['temperature']['courante_c'], 70.0)
        self.assertEqual(r1['temperature']['vram_c'], 74.0)
        self.assertEqual(r1['temperature']['max_c'], 100.0)
        self.assertEqual(r1['ventilateur'], {'rpm': 2400, 'etat': 'tourne'})
        self.assertEqual(r1['frequence_mhz'], 2500)
        self.assertEqual(r1['vram']['totale_mib'], 32768.0)        # BAR 32 Gio, pas la fenêtre de pont
        self.assertAlmostEqual(r1['vram']['utilisee_mib'], 30937228 / 1024.0, places=1)
        self.assertIsNone(r1['activite']['gpu_pct'])                # arborescence figée : aucun delta de cycles
        self.assertEqual(r1['etat'], 'actif')                       # 2 requêtes en cours (API du moteur)
        self.assertTrue(r1['charge'])
        self.assertEqual(r1['activite']['requetes_en_cours'], 2)
        self.assertEqual(r1['modeles'], ['qwen3.8-27b-exl3'])
        clav = {s['cle']: s for s in r1['services']}
        self.assertIn('vllm', clav)
        self.assertIn('affichage', clav)
        self.assertTrue(clav['vllm']['actif'])
        self.assertFalse(clav['affichage']['actif'])
        self.assertEqual(sorted(clav['vllm']['pids']), [12619])
        # deuxième relevé : occupation GPU par delta des cycles (le moteur calcule : 100 %)
        client_factice(self.root, '12619', 'VLLM::EngineCor', 30937228, {'ccs': 60000, 'bcs': 60000}, 125000)
        r2 = s.mesurer(maintenant=1002.0, fetch=faux_fetch(infos(en_cours=1, attente=0)))
        self.assertEqual(r2['intervalle_s'], 2.0)
        self.assertEqual(r2['activite']['gpu_pct'], 100.0)
        self.assertEqual(r2['etat'], 'actif')

    # -- chargé ≠ actif -------------------------------------------------------------------------------
    def test_charge_au_repos_puis_actif(self):
        carte_factice(self.root)
        client_factice(self.root, '12619', 'VLLM::EngineCor', 30937228, {'ccs': 1000, 'bcs': 1000}, 100000)
        s = b70.Sonde(self.cfg())
        r1 = s.mesurer(maintenant=1000.0, fetch=faux_fetch(infos(en_cours=0)))
        self.assertTrue(r1['charge'])
        self.assertFalse(r1['actif'])
        self.assertEqual(r1['etat'], 'charge')
        # au repos : l'horloge GPU avance, aucun cycle de calcul ne progresse => occupation 0 %
        client_factice(self.root, '12619', 'VLLM::EngineCor', 30937228, {'ccs': 1000, 'bcs': 1000}, 125000)
        r2 = s.mesurer(maintenant=1002.5, fetch=faux_fetch(infos(en_cours=0)))
        self.assertEqual(r2['activite']['gpu_pct'], 0.0)
        self.assertFalse(r2['actif'])
        self.assertTrue(r2['charge'])
        self.assertEqual(r2['etat'], 'charge')
        # le calcul reprend : cycles + requête => actif
        client_factice(self.root, '12619', 'VLLM::EngineCor', 30937228, {'ccs': 60000, 'bcs': 60000}, 150000)
        r3 = s.mesurer(maintenant=1005.0, fetch=faux_fetch(infos(en_cours=1)))
        self.assertEqual(r3['activite']['gpu_pct'], 100.0)
        self.assertEqual(r3['etat'], 'actif')

    def test_arret_sans_calcul(self):
        carte_factice(self.root, temp_pkg=45000)
        client_factice(self.root, '9698', 'Xwayland', 0, {'ccs': 0}, 100)
        s = b70.Sonde(self.cfg())
        muet = faux_fetch(infos(dispo=False, raison='moteur d’inférence injoignable (URLError)'))
        s.mesurer(maintenant=1000.0, fetch=muet)
        client_factice(self.root, '9698', 'Xwayland', 0, {'ccs': 0}, 250)
        r1 = s.mesurer(maintenant=1002.5, fetch=muet)
        self.assertFalse(r1['charge'])
        self.assertFalse(r1['actif'])
        self.assertEqual(r1['activite']['gpu_pct'], 0.0)
        self.assertEqual(r1['etat'], 'arrete')
        self.assertEqual(r1['etat_label'], 'arrêté — aucun calcul')
        self.assertIsNone(r1['activite']['requetes_en_cours'])
        self.assertTrue(any('inférence' in a for a in r1['avertissements']))

    # -- ventilateur : mesuré, arrêté, inconnu -------------------------------------------------------
    def test_ventilateur_arrete_mesure(self):
        carte_factice(self.root, fan=0)
        s = b70.Sonde(self.cfg())
        r = s.mesurer(maintenant=1000.0, fetch=faux_fetch(infos(en_cours=0)))
        self.assertEqual(r['ventilateur'], {'rpm': 0, 'etat': 'arrete'})
        self.assertTrue(any('arrêté' in a for a in r['avertissements']))

    def test_ventilateur_inconnu_si_capteur_absent(self):
        carte_factice(self.root, avec_fan=False)
        s = b70.Sonde(self.cfg())
        r = s.mesurer(maintenant=1000.0, fetch=faux_fetch(infos(en_cours=0)))
        self.assertIsNone(r['ventilateur']['rpm'])
        self.assertEqual(r['ventilateur']['etat'], 'inconnu')
        self.assertTrue(any('ventilateur' in a.lower() for a in r['avertissements']))
        self.assertNotIn(0, [r['ventilateur']['rpm']])     # jamais un 0 inventé

    def test_temperature_absente(self):
        carte_factice(self.root, avec_temp=False)
        s = b70.Sonde(self.cfg())
        r = s.mesurer(maintenant=1000.0, fetch=faux_fetch(infos(en_cours=0)))
        self.assertIsNone(r['temperature']['courante_c'])
        self.assertIsNone(r['temperature']['vram_c'])
        self.assertTrue(any('Température indisponible' in a for a in r['avertissements']))
        self.assertEqual(r['etat'], 'arrete')              # l'activité reste mesurable sans température

    # -- carte absente / mauvaise carte ---------------------------------------------------------------
    def test_mauvaise_carte_ignoree(self):
        carte_factice(self.root, card='card2', pci_id='1002:164E', pilote='amdgpu', slot='0000:08:00.0')
        s = b70.Sonde(self.cfg())
        r = s.mesurer(maintenant=1000.0, fetch=faux_fetch(infos()))
        self.assertFalse(r['disponible'])
        self.assertIn('1002:164e', r['cartes_vues'])
        self.assertIn('GPU B70 introuvable', r['raison'])
        self.assertNotIn('temperature', r)
        self.assertNotIn('vram', r)

    def test_vram_totale_illisible(self):
        sysfs = carte_factice(self.root)
        (sysfs / 'bus' / 'pci' / 'devices' / SLOT / 'resource').unlink()
        client_factice(self.root, '12619', 'VLLM::EngineCor', 102400, {'ccs': 0}, 100)
        s = b70.Sonde(self.cfg())
        r = s.mesurer(maintenant=1000.0, fetch=faux_fetch(infos(en_cours=0)))
        self.assertIsNone(r['vram']['totale_mib'])
        self.assertIsNone(r['vram']['pourcentage'])
        self.assertTrue(any('VRAM totale' in a for a in r['avertissements']))

    # -- premier relevé et cache ---------------------------------------------------------------------
    def test_cache_court_et_intervalle(self):
        carte_factice(self.root)
        client_factice(self.root, '12619', 'VLLM::EngineCor', 1024, {'ccs': 0}, 100)
        cfg = b70.Config(sysfs=self.root / 'sys', proc=self.root / 'proc',
                         vllm_url='http://127.0.0.1:9', ttl=60, timeout=0.05)
        s = b70.Sonde(cfg)
        r1 = s.releve(maintenant=1000.0, fetch=faux_fetch(infos(en_cours=0)))
        self.assertFalse(r1['cache'])
        r2 = s.releve(maintenant=1001.0)
        self.assertTrue(r2['cache'])                 # servi par le cache : aucun nouvel accès disque
        self.assertEqual(r2['releve_at'], r1['releve_at'])

    # -- sonde globale et réinitialisation -----------------------------------------------------------
    def test_reinitialiser(self):
        b70.reinitialiser()
        s1 = b70.sonde()
        self.assertIs(s1, b70.sonde())          # une seule sonde par service
        b70.reinitialiser()
        self.assertIsNot(s1, b70.sonde())       # réinitialiser oublie l'état (relevé précédent compris)


class B70Routes(unittest.TestCase):
    """Route authentifiée /api/atelier/b70 et ressource statique /atelier-b70.js (vrai Handler)."""

    @classmethod
    def setUpClass(cls):
        _tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False)
        _tok.write('fixture-token')
        _tok.close()
        os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
        os.environ.setdefault('GONA_MC_LEGACY_TOKEN_FILE', _tok.name)
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import server
        cls.server = server

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        carte_factice(self.root)
        client_factice(self.root, '12619', 'VLLM::EngineCor', 2048, {'ccs': 0}, 100)
        cfg = b70.Config(sysfs=self.root / 'sys', proc=self.root / 'proc',
                         vllm_url='http://127.0.0.1:9', ttl=0, timeout=0.05)
        b70._SONDE = b70.Sonde(cfg)
        srv = self.server
        self.patches = [
            patch.object(b70, 'sonde', lambda: b70._SONDE),
            patch.object(srv, 'TOKEN', 'fixture-token'),
            patch.object(srv, 'COOKIE', 'fixture-cookie'),
            patch.object(srv, 'KANBAN_DB', self.root / 'absent' / 'kanban.db'),
            patch.object(srv, 'PROFILE', self.root),
            patch.dict(os.environ, {'GONA_MC_ATELIER': '1'}),
        ]
        for p in self.patches:
            p.start()
        self.http = srv.ThreadingHTTPServer(('127.0.0.1', 0), srv.Handler)
        self.thread = threading.Thread(target=self.http.serve_forever)
        self.thread.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        for p in reversed(self.patches):
            p.stop()
        b70.reinitialiser()
        self.tmp.cleanup()

    def requete(self, chemin, cookie=True):
        conn = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=10)
        h = {'Cookie': 'gona_mc=fixture-cookie'} if cookie else {}
        conn.request('GET', chemin, headers=h)
        r = conn.getresponse()
        brut = r.read()
        tete = dict(r.getheaders())
        conn.close()
        try:
            charge = json.loads(brut)
        except ValueError:
            charge = brut
        return r.status, tete, charge

    def test_route_b70_exige_la_session(self):
        s, _, _ = self.requete('/api/atelier/b70', cookie=False)
        self.assertEqual(s, 401)

    def test_route_b70_releve_reel_json(self):
        s, tete, d = self.requete('/api/atelier/b70')
        self.assertEqual(s, 200)
        self.assertIn('application/json', tete.get('Content-Type', ''))
        self.assertTrue(d['ok'])
        self.assertTrue(d['disponible'])
        self.assertEqual(d['gpu']['id_pci'], '8086:e223')
        self.assertEqual(d['temperature']['courante_c'], 70.0)
        self.assertEqual(d['ventilateur']['rpm'], 2400)
        self.assertEqual(d['vram']['totale_mib'], 32768.0)
        self.assertIn('releve_at', d)
        self.assertIsNone(d['activite']['requetes_en_cours'])   # pas de moteur joignable dans ce banc

    def test_ressource_b70_servie(self):
        s, tete, corps = self.requete('/atelier-b70.js')
        self.assertEqual(s, 200)
        self.assertIn('javascript', tete.get('Content-Type', ''))
        self.assertIn(b'AtelierB70', corps)

    def test_health_annonce_la_sonde(self):
        s, _, d = self.requete('/api/atelier/health')
        self.assertEqual(s, 200)
        self.assertTrue(d['b70'])

    def test_page_atelier_charge_le_module(self):
        s, _, corps = self.requete('/atelier')
        self.assertEqual(s, 200)
        self.assertIn(b'atelier-b70.js', corps)
        self.assertLess(corps.index(b'atelier-b70.js'), corps.index(b'src="atelier.js"'))

    def test_sonde_absente_repond_indisponible(self):
        with patch.object(self.server, '_atelier_b70', None):
            s, _, d = self.requete('/api/atelier/b70')
        self.assertEqual(s, 200)
        self.assertFalse(d['disponible'])
        self.assertIn('absente', d['raison'])

    def test_sonde_en_erreur_repond_indisponible(self):
        class Boom:
            def sonde(self):
                return self
            def releve(self):
                raise RuntimeError('capteur en panne')
        with patch.object(self.server, '_atelier_b70', Boom()):
            s, _, d = self.requete('/api/atelier/b70')
        self.assertEqual(s, 200)
        self.assertFalse(d['ok'])
        self.assertFalse(d['disponible'])
        self.assertIn('RuntimeError', d['raison'])


if __name__ == '__main__':
    unittest.main()
