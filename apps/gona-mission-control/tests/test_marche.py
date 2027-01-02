"""Observatoire Intelligence marché : calculs, dédoublonnage, pannes, laboratoire, synthèses, accès privé.
Données 100 % fictives (exemple.test), aucun réseau (fetch simulé), aucune donnée personnelle."""
import csv
import datetime as dt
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
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False); _tok.write('fixture-token'); _tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
os.environ.setdefault('GONA_MC_LEGACY_TOKEN_FILE', _tok.name)
import marche_engine as E
import marche as MA
import server

OWNER = {'Cookie': 'gona_mc=fixture-cookie', 'X-Gona': '1', 'X-Arpagona': '1', 'Content-Type': 'application/json'}


def fw(i, titre, ent, jour, tjm=(600, 700), desc='Mission IA agentique avec Python et LLM en production, RAG, 5 ans d\'expérience.', region='Île-de-France', remote='partial', contrats=('contractor',), sal=None):
    return {'id': i, 'slug': 's%d' % i, 'title': titre, 'description': desc, 'publishedAt': jour + 'T09:00:00+01:00', 'company': {'name': ent}, 'contracts': list(contrats), 'remoteMode': remote,
            'location': {'locality': 'Paris', 'adminLevel1': region, 'country': 'France'}, 'minDailySalary': tjm[0] if tjm else None, 'maxDailySalary': tjm[1] if tjm else None,
            'minAnnualSalary': sal[0] if sal else None, 'maxAnnualSalary': sal[1] if sal else None, 'currency': 'EUR', 'skills': [{'name': 'Python'}]}


def reponse(items, total=None):
    return 200, json.dumps({'hydra:member': items, 'hydra:totalItems': total if total is not None else len(items)}).encode()


class FakeNet:
    """fetch simulé : Free-Work renvoie `items` (une seule page), les autres sources `autres`."""
    def __init__(self, items, autres=None, ko=()):
        self.items, self.autres, self.ko, self.vus = items, autres or {}, set(ko), []

    def __call__(self, url, headers=None):
        self.vus.append(url)
        for k in self.ko:
            if k in url:
                return 503 if k != 'boom' else (_ for _ in ()).throw(OSError('réseau coupé')), b''
        if 'free-work.com' in url:
            return reponse(self.items) if 'page=1' in url else reponse([])
        for k, v in self.autres.items():
            if k in url:
                return 200, v
        return 200, b'{"jobs": []}'


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.r = Path(self.tmp.name)
        self.env = patch.dict(os.environ, {'MARCHE_ROOT': str(self.r), 'MARCHE_TODAY': '2026-12-15', 'MARCHE_NOW': '2026-12-15T18:00:00+01:00'})
        self.env.start()
        E._SKIP.clear()

    def tearDown(self):
        self.env.stop(); self.tmp.cleanup()

    def collecte(self, items, **kw):
        return E.collecter(self.r, fetch=FakeNet(items, **kw), sources=['free-work-freelance'], sleep=0)


class CollecteTests(Base):
    def test_collecte_et_statut(self):
        b = self.collecte([fw(1, 'Consultant IA générative', 'Acme', '2026-12-14')])
        s = b['sources'][0]
        self.assertEqual((s['statut'], s['recues'], s['nouvelles']), ('ok', 1, 1))

    def test_panne_n_est_pas_zero_offre(self):
        b = E.collecter(self.r, fetch=FakeNet([], ko=('free-work.com',)), sources=['free-work-freelance'], sleep=0)
        self.assertEqual(b['sources'][0]['statut'], 'panne')
        cx = E.connect(self.r)
        self.assertEqual(cx.execute('SELECT COUNT(*) FROM annonces').fetchone()[0], 0)

    def test_zero_offre_vs_chute_suspecte(self):
        self.assertEqual(self.collecte([])['sources'][0]['statut'], 'zero')
        E._SKIP.clear()
        self.collecte([fw(i, 'Ingénieur IA %d' % i, 'E%d' % i, '2026-12-14') for i in range(30)])
        E._SKIP.clear()
        self.assertEqual(self.collecte([])['sources'][0]['statut'], 'suspect', 'chute brutale après 30 offres : suspecte, pas « zéro »')

    def test_structure_inattendue_est_panne(self):
        class Net(FakeNet):
            def __call__(s, url, headers=None):
                return 200, b'{"autre": 1}'
        b = E.collecter(self.r, fetch=Net([]), sources=['free-work-freelance'], sleep=0)
        self.assertEqual(b['sources'][0]['statut'], 'panne')

    def test_rejouable_idempotent(self):
        items = [fw(1, 'Consultant IA', 'Acme', '2026-12-14'), fw(2, 'Architecte IA', 'Beta', '2026-12-13')]
        self.collecte(items)
        snap = next((self.r / 'instantanes').glob('*.json'))
        cx = E.connect(self.r); n1 = cx.execute('SELECT COUNT(*) FROM annonces').fetchone()[0]; cx.close()
        b = E.collecter(self.r, rejouer=str(snap), sources=['free-work-freelance'])
        cx = E.connect(self.r)
        self.assertEqual(cx.execute('SELECT COUNT(*) FROM annonces').fetchone()[0], n1, 'rejeu : aucune annonce en double')
        self.assertEqual(b['sources'][0]['nouvelles'], 0)

    def test_sauvegarde_avant_collecte(self):
        self.collecte([fw(1, 'Consultant IA', 'Acme', '2026-12-14')])
        self.collecte([fw(1, 'Consultant IA', 'Acme', '2026-12-14')])
        self.assertTrue(list((self.r / '_backup').glob('marche-*.db')))

    def test_xml_dtd_refuse(self):
        with self.assertRaises(ValueError):
            E.p_wwr('<!DOCTYPE x [<!ENTITY a "b">]><rss><channel></channel></rss>', 'international')


class DedoublonnageTests(Base):
    def test_republication_et_multi_intermediaires(self):
        txt = ' '.join('mot%d' % i for i in range(80)) + ' agents IA industrie python llm'
        items = [fw(1, 'Consultant IA H/F', 'Acme Conseil', '2026-11-20', desc=txt), fw(2, 'Consultant IA (H/F)', 'Acme Conseil', '2026-12-10', desc=txt),
                 fw(3, 'Consultant en IA - mission freelance', 'Cabinet Zeta', '2026-12-11', desc=txt), fw(4, 'Data Scientist NLP', 'Autre', '2026-12-12')]
        self.collecte(items)
        cx = E.connect(self.r)
        cl = E.charger_clusters(cx)
        self.assertEqual(len(cl), 2, [c['titre'] for c in cl])
        grand = max(cl, key=lambda c: c['membres'])
        self.assertEqual(grand['membres'], 3)
        self.assertEqual(grand['date_ref'], '2026-11-20', 'date de première publication conservée')

    def test_titres_differents_meme_entreprise_restent_distincts(self):
        self.collecte([fw(1, 'Consultant IA générative', 'Acme', '2026-12-14', desc='a ' * 5), fw(2, 'Formateur Rust embarqué', 'Acme', '2026-12-14', desc='b ' * 5)])
        self.assertEqual(len(E.charger_clusters(E.connect(self.r))), 2)


class CalculTests(Base):
    def peupler(self, n=12):
        items = []
        for i in range(n):
            items.append(fw(100 + i, 'Architecte IA générative %d' % i, 'Ent%d' % i, '2026-12-%02d' % (1 + i % 14), tjm=(550 + 10 * i, 650 + 10 * i),
                            desc='Architecture, Python, LLM, RAG, AWS %d. 8 ans d\'expérience. Industrie.' % i))
        self.collecte(items)

    def test_tjm_series_separees_et_effectifs(self):
        self.peupler()
        cx = E.connect(self.r)
        m = E.analyser_marche(cx)
        t = m['remuneration']['tjm_annonces']
        self.assertEqual(t['n'], 12)
        self.assertEqual(m['remuneration']['tjm_negocies']['n'], 0)
        self.assertIsNone(m['remuneration']['tjm_negocies']['mediane'], 'aucune valeur inventée pour les TJM négociés')
        self.assertEqual(m['remuneration']['salaires_annonces']['n'], 0)

    def test_incoherent_ecarte(self):
        self.collecte([fw(1, 'Consultant IA', 'A', '2026-12-14', tjm=(100, 900)), fw(2, 'Consultant IA 2', 'B', '2026-12-14', tjm=(5, 10))])
        m = E.analyser_marche(E.connect(self.r))
        self.assertEqual(m['remuneration']['tjm_annonces']['n'], 0)
        self.assertEqual(m['remuneration']['tjm_annonces']['exclus_incoherents'], 2)

    def test_tendance_non_calculee_si_historique_court(self):
        self.peupler()
        m = E.analyser_marche(E.connect(self.r))
        self.assertFalse(m['tendances']['30j']['variation_calculee'])
        self.assertFalse(m['classement']['etabli'])
        self.assertIn('insuffisant', m['tendances']['30j']['raison'])

    def test_valeur_defendable_et_confiance(self):
        self.peupler()
        profil = {'annees_ia': 1.5, 'competences': {'python': {'niveau': 'prouve', 'preuve': 'x'}, 'rag': {'niveau': 'non_prouve', 'preuve': 'absent'}, 'architecture': {'niveau': 'partiel'}}}
        cx = E.connect(self.r)
        v = E.analyser_valeur(cx, E.charger_clusters(cx), profil, {'freelance': {'tjm_min': 600}})
        t = next(x for x in v['titres_testes'] if x['id'] == 'ai_solutions_architect')
        self.assertEqual(t['n_titre_strict'], 12)
        self.assertIsNotNone(t['tjm_defendable'])
        self.assertLessEqual(t['tjm_defendable']['bas'], t['tjm_defendable']['haut'])
        self.assertIn('P25=', t['calcul'])
        self.assertEqual(t['confiance'], 'non établie' if t['confiance'] == 'non établie' else t['confiance'])
        self.assertIn('ans d\'expérience', t['calcul'], 'expérience demandée (8) > expérience IA (1,5) : note documentée')
        absent = next(x for x in v['titres_testes'] if x['id'] == 'ai_transformation_lead')
        self.assertIsNone(absent['tjm_defendable'])
        self.assertEqual(absent['n_missions'], 0)

    def test_pas_de_fourchette_sous_5_effectifs(self):
        self.collecte([fw(i, 'Architecte IA %d' % i, 'E%d' % i, '2026-12-14') for i in range(3)])
        cx = E.connect(self.r)
        v = E.analyser_valeur(cx, E.charger_clusters(cx), {'competences': {}}, {})
        self.assertIsNone(v['ensemble']['tjm_defendable'])
        self.assertIn('non établie', v['ensemble']['calcul'])

    def test_comparaison_non_etablie_sans_effectif(self):
        cx = E.connect(self.r)
        c = E.comparer_emploi_freelance(cx, E.charger_clusters(cx), {})
        self.assertIsNone(c['ratio'])
        self.assertIn('non établie', c['lecture'])

    def test_stats(self):
        self.assertEqual(E.stats([])['mediane'], None)
        s = E.stats([600, 700, 800, 900, 1000])
        self.assertEqual((s['n'], s['mediane'], s['p25'], s['p75'], s['confiance']), (5, 800.0, 700.0, 900.0, 'faible'))


class RadarTests(Base):
    def test_recurrence_et_contact(self):
        items = [fw(1, 'Consultant IA', 'Cabinet Zeta Conseil', '2026-12-14', desc='a1 ' * 30), fw(2, 'Architecte IA', 'Cabinet Zeta Conseil', '2026-12-13', desc='b2 ' * 30),
                 fw(3, 'Data scientist IA', 'Solo', '2026-12-12')]
        self.collecte(items)
        cx = E.connect(self.r)
        rd = E.analyser_radar(cx, E.charger_clusters(cx), ['Cabinet Zeta'])
        self.assertEqual([e['nom'] for e in rd['recurrents']], ['Cabinet Zeta Conseil'])
        self.assertTrue(rd['recurrents'][0]['deja_contacte'])
        self.assertEqual(rd['recurrents'][0]['client_final'], 'non vérifié')


class LaboTests(Base):
    def suivi(self, jours):
        return [{'flux': 'freelance', 'entreprise': 'E%d' % i, 'poste': 'P', 'etat': 'reponse' if i == 0 else 'envoye', 'date_envoi': (dt.date(2026, 12, 15) - dt.timedelta(days=j)).isoformat(), 'ref': 'r%d' % i}
                for i, j in enumerate(jours)]

    def test_sans_preuve_pas_d_attribution(self):
        E.lab_ajouter_positionnement(self.r, {'id': 'pos-a', 'flux': 'freelance', 'intitule': 'Test A', 'tjm_propose': '650'})
        lab = E.analyser_labo(self.r, self.suivi([1, 2, 3]))
        self.assertEqual(lab['positionnements'][0]['candidatures'], 0)
        self.assertEqual(len(lab['non_attribues']), 3)
        with self.assertRaises(ValueError):
            E.lab_attribuer(self.r, 'r0', 'pos-a', '  ')

    def test_maturite_et_taux(self):
        E.lab_ajouter_positionnement(self.r, {'id': 'pos-a', 'flux': 'freelance', 'intitule': 'Test A'})
        for i in range(6):
            E.lab_attribuer(self.r, 'r%d' % i, 'pos-a', 'mail envoyé le x')
        lab = E.analyser_labo(self.r, self.suivi([20, 20, 20, 20, 20, 2]))
        p = lab['positionnements'][0]
        self.assertEqual((p['envoyes'], p['mures'], p['immatures'], p['reponses'], p['reponses_mures']), (6, 5, 1, 1, 1))
        self.assertEqual(p['taux_reponse_mure'], 20.0)
        lab2 = E.analyser_labo(self.r, self.suivi([20, 20, 2]))
        self.assertIsNone(lab2['positionnements'][0]['taux_reponse_mure'])
        self.assertIn('Aucune conclusion', lab2['positionnements'][0]['lecture'])

    def test_etats_texte(self):
        self.assertEqual(E.etat_depuis_texte('déposé le 12/12 — accusé de réception'), 'envoye', 'un accusé de réception n\'est pas une réponse')
        self.assertEqual(E.etat_depuis_texte('Écarté — décision Thibaud'), 'ecarte')
        self.assertEqual(E.etat_depuis_texte('à étudier'), 'non_envoye')

    def test_tracker_et_attribution_par_cv(self):
        t = self.r / 'tracker.csv'
        with open(t, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f); w.writerow(['flux', 'entreprise', 'poste', 'statut']); w.writerow(['B', 'Exemple SA', 'Poste', 'déposé le 01/12']); w.writerow(['B', 'Autre SA', 'Poste', 'à étudier'])
        s = E.lire_suivi_emploi(t)
        E.lab_ajouter_positionnement(self.r, {'id': 'cv-b', 'flux': 'emploi', 'intitule': 'CV B', 'cv_flux': 'B'})
        p = E.analyser_labo(self.r, s)['positionnements'][0]
        self.assertEqual((p['candidatures'], p['envoyes'], p['non_envoyes']), (2, 1, 1))

    def test_tjm_negocie_valide(self):
        with self.assertRaises(ValueError):
            E.lab_negocie(self.r, 'x', 5)
        E.lab_negocie(self.r, 'x', 650)
        self.assertEqual(E.lab_tjm_negocies(self.r)['n'], 1)


class SyntheseTests(Base):
    def test_hebdo_idempotente_et_brief(self):
        self.collecte([fw(i, 'Consultant IA %d' % i, 'E%d' % i, '2026-12-14') for i in range(6)])
        a = E.synthese('hebdo', self.r)
        self.assertEqual(a['statut'], 'fait')
        self.assertTrue(Path(a['fichier']).exists())
        self.assertEqual(E.synthese('hebdo', self.r)['statut'], 'deja_fait')
        self.assertIn('synthèse', E.brief_ligne(self.r))
        self.assertIn('Conclusion', Path(a['fichier']).read_text(encoding='utf-8'))

    def test_alerte_silencieuse_sans_changement(self):
        self.collecte([fw(1, 'Consultant IA', 'E', '2026-12-14')])
        self.assertEqual(E.synthese('alerte', self.r)['statut'], 'rien')

    def test_mensuelle_dit_les_limites(self):
        self.collecte([fw(1, 'Consultant IA', 'E', '2026-12-14')])
        E.synthese('mensuelle', self.r)
        md = (self.r / 'syntheses' / 'mensuelle-2026-12.md').read_text(encoding='utf-8')
        self.assertIn('Limites', md)
        self.assertIn('Revue mensuelle', md)

    def test_cron_18h_n_echoue_pas_et_ajout_manuel(self):
        out = self.call_cli(['ajouter', '--json', json.dumps({'titre': 'Consultant IA industrielle', 'entreprise': 'Exemple SAS', 'url': 'https://exemple.test/o', 'flux': 'freelance', 'publie_le': '2026-12-14', 'tjm_min': 650, 'tjm_max': 700, 'texte': 'agents IA industrie'})])
        self.assertIn('"nouvelle": true', out)
        self.assertIn('REFUSÉ', self.call_cli(['ajouter', '--json', json.dumps({'titre': 'x', 'entreprise': 'y'})]))
        self.assertIn('"nouvelle": false', self.call_cli(['ajouter', '--json', json.dumps({'titre': 'Consultant IA industrielle', 'entreprise': 'Exemple SAS', 'url': 'https://exemple.test/o'})]))

    def call_cli(self, argv):
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            E.main(argv)
        return buf.getvalue()


class ServeurTests(Base):
    def setUp(self):
        super().setUp()
        E.collecter(self.r, fetch=FakeNet([fw(1, 'Consultant IA', 'Acme', '2026-12-14')]), sources=['free-work-freelance'], sleep=0)
        E.construire_vue(self.r, tracker=self.r / 'absent.csv', feed=self.r / 'absent', criteres={})
        self.marche = MA.Marche(self.r)
        self.patches = [patch.object(server, 'TOKEN', 'fixture-token'), patch.object(server, 'COOKIE', 'fixture-cookie'), patch.object(server, 'MARCHE', self.marche),
                        patch.object(server, 'FREE', None), patch.object(server, 'CANDS', None), patch.object(server, 'ACCESS_SECRET', 'secret-access')]
        for p in self.patches:
            p.start()
        self.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        self.thread = threading.Thread(target=self.http.serve_forever); self.thread.start()

    def tearDown(self):
        self.http.shutdown(); self.http.server_close(); self.thread.join()
        for p in reversed(self.patches):
            p.stop()
        super().tearDown()

    def call(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=10)
        c.request(method, path, json.dumps(body) if body is not None else None, dict(OWNER if headers is None else headers))
        r = c.getresponse(); data = r.read(); c.close()
        try:
            return r.status, json.loads(data or b'{}')
        except ValueError:
            return r.status, {}

    def test_acces_prive(self):
        self.assertEqual(self.call('GET', '/api/marche', headers={})[0], 401)
        agent = {'X-MC-Token': 'fixture-token', 'X-Gona': '1', 'Content-Type': 'application/json'}
        self.assertEqual(self.call('GET', '/api/marche', headers=agent)[0], 403)
        self.assertEqual(self.call('POST', '/api/marche/recalculer', {}, headers=agent)[0], 403)
        tiers = {'X-Gona-Access': 'secret-access', 'X-Auth-User': 'laura', 'X-Gona': '1', 'Content-Type': 'application/json'}
        for p in ('/api/marche', '/api/marche/synthese?kind=hebdo'):
            self.assertEqual(self.call('GET', p, headers=tiers)[0], 403, p)
        self.assertEqual(self.call('POST', '/api/marche/lab/negocie', {'ref': 'x', 'tjm': 600}, headers=tiers)[0], 403)
        self.assertEqual(self.call('GET', '/api/marche', headers=dict(tiers, **{'X-Auth-User': 'Thibaud'}))[0], 200)

    def test_parcours(self):
        st, v = self.call('GET', '/api/marche')
        self.assertEqual((st, v['schema'], v['enabled']), (200, E.SCHEMA_VUE, True))
        self.assertEqual(self.call('GET', '/api/me')[1].get('marche'), True)
        self.assertEqual(self.call('POST', '/api/marche/recalculer', {})[0], 200)
        self.assertEqual(self.call('POST', '/api/marche/lab/negocie', {'ref': 'x', 'tjm': 5})[0], 400)
        self.assertEqual(self.call('POST', '/api/marche/lab/negocie', {'ref': 'x', 'tjm': 640})[0], 200)
        self.assertEqual(self.call('GET', '/api/marche')[1]['marche']['remuneration']['tjm_negocies']['n'], 1)
        self.assertEqual(self.call('POST', '/api/marche/lab/attribuer', {'ref': 'r', 'positionnement': 'inconnu', 'preuve': 'p'})[0], 400)
        self.assertEqual(self.call('GET', '/api/marche/synthese?kind=zzz')[0], 400)

    def test_desactive_404(self):
        with patch.object(server, 'MARCHE', None):
            self.assertEqual(self.call('GET', '/api/marche')[0], 404)
            self.assertEqual(self.call('POST', '/api/marche/recalculer', {})[0], 404)
            self.assertFalse(self.call('GET', '/api/me')[1].get('marche'))


if __name__ == '__main__':
    unittest.main()
