"""Actions validées par Thibaud, pas exécutées après 24 h, qui demandent un geste de lui : une seule question dans
« À toi », 3 au maximum, jamais une panne technique, jamais une carte close ou déjà déposée (audit 26/12/2026, amél. 2).

Données entièrement synthétiques (base Kanban jetable, dossier QCM temporaire) : aucune carte réelle, aucun envoi.
"""
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False); _tok.write('fixture-token'); _tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
import atoi
import qcm

T1, T2, T3, T4, T5 = 't_11111111', 't_22222222', 't_33333333', 't_44444444', 't_55555555'
SCHEMA = """create table tasks(id text primary key, title text, status text, assignee text, block_kind text, worker_pid integer,
  completed_at integer, result text, body text, created_at integer, priority integer);
create table task_events(id integer primary key autoincrement, task_id text, run_id integer, kind text, payload text, created_at integer);
create table task_comments(id integer primary key autoincrement, task_id text, author text, body text, created_at integer);"""

VALIDE = '# Mission bornée — décision validée dans « À toi »\n\n**Validée par Thibaud** : Oui, dépose.\n'
ANTI_ROBOT = ("Rien déposé. Garde OK, mais Hellowork renvoie un contrôle anti-bot Cloudflare « Un instant… » qui ne se lève pas "
              "(3 essais, 2 sessions Chrome). Je ne le contourne pas. Option recommandée : tu passes le contrôle une fois sur le "
              "bureau physique, je reprends alors le formulaire.")
BUDGET = ("Budget du run épuisé avant de finir. Profil Free-Work commencé mais non publié : onboarding arrêté à « Complétion » "
          "(champs expériences manquants).")


class FauxKanban:
    def __init__(self, path):
        self.path = Path(path)
        c = self.conn(); c.executescript(SCHEMA); c.commit(); c.close()

    def conn(self):
        return sqlite3.connect(self.path, timeout=10)

    def carte(self, card=T1, titre='À toi — lancer : Externatic — AI Lead, 50–75 k€. On dépose ?', body=VALIDE, status='blocked',
              kind='capability', age_h=72, prio=5, motif=ANTI_ROBOT, ts=None, commentaires=()):
        now = time.time() if ts is None else ts
        c = self.conn()
        c.execute('delete from tasks where id=?', (card,)); c.execute('delete from task_events where task_id=?', (card,))
        c.execute('delete from task_comments where task_id=?', (card,))
        c.execute('insert into tasks(id,title,status,assignee,block_kind,body,created_at,priority) values(?,?,?,?,?,?,?,?)',
                  (card, titre, status, 'gpt5', kind, body, int(now - age_h * 3600), prio))
        if motif:
            c.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)',
                      (card, 'blocked', json.dumps({'kind': kind, 'reason': motif}), int(now - 3600)))
        for auteur, texte, age in commentaires:
            c.execute('insert into task_comments(task_id,author,body,created_at) values(?,?,?,?)',
                      (card, auteur, texte, int(now - age * 3600)))
        c.commit(); c.close()

    def set(self, card, **cols):
        c = self.conn()
        for k, v in cols.items():
            c.execute('update tasks set %s=? where id=?' % k, (v, card))
        c.commit(); c.close()

    def commenter(self, card, auteur, texte, age_h=1):
        c = self.conn()
        c.execute('insert into task_comments(task_id,author,body,created_at) values(?,?,?,?)',
                  (card, auteur, texte, int(time.time() - age_h * 3600)))
        c.commit(); c.close()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); root = Path(self.tmp.name)
        self.root = root / 'qcm'; (self.root / 'sets').mkdir(parents=True)
        self._old_rep = os.environ.get('GONA_MC_REPONSES_DIR')
        os.environ['GONA_MC_REPONSES_DIR'] = str(root / 'reponses')
        self.k = FauxKanban(root / 'kanban.db')
        self.patches = [patch.object(qcm, 'QCM_DIR', self.root), patch.object(qcm, 'DECISIONS', self.root / 'decisions.jsonl'),
                        patch.object(qcm, '_kanban_db', lambda board: self.k.path),
                        patch.object(qcm, '_cli', self._cli), patch.object(qcm, '_helper_triage', self._helper),
                        patch.object(atoi, 'db_path', lambda board: self.k.path)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        if self._old_rep is None: os.environ.pop('GONA_MC_REPONSES_DIR', None)
        else: os.environ['GONA_MC_REPONSES_DIR'] = self._old_rep
        self.tmp.cleanup()

    def _cli(self, *args):
        a = list(args)
        if a[:2] == ['--board', 'gona']:
            a = a[2:]
        if a[0] == 'unblock':
            self.k.set(a[1], status='ready')
            return
        if a[0] == 'comment':
            return
        raise AssertionError('geste inattendu : %r' % (args,))

    def _helper(self, board, card, event):
        self.k.set(card, status='ready')

    def lots(self):
        return sorted(x.name for x in (self.root / 'sets').glob('*.json'))

    def lot_de(self, card=T1):
        liens = atoi._liens()
        return next((v for v in liens.values() if v.get('carte') == card and v.get('lot')), {})

    def question_de(self, card=T1):
        return (atoi.etat_lot(self.lot_de(card)['lot']) or {}).get('items', [{}])[0]


class GestesTests(Base):
    def test_oui_brief_arrete_par_thibaud_sans_ordre(self):
        self.k.carte(body=VALIDE + 'Ne relance jamais une carte arrêtée par Thibaud.')
        atoi.balayer()
        lot = self.lot_de()['lot']
        qcm.answer(lot, 'q1', 'oui', run_hook=False, resume=False)
        self.assertEqual(qcm.reprendre(lot)['reprise']['etat'], 'faite')
        self.assertEqual(qcm._diag('gona', T1)['status'], 'ready')

    def test_oui_apres_commentaire_stop_ou_verrou(self):
        for card in (T1, T2):
            self.k.carte(card)
            atoi.balayer()
            lot = self.lot_de(card)['lot']
            if card == T1:
                self.k.commenter(card, 'mission-control', 'Arrêtée par Thibaud depuis le chat', 2)
                self.k.commenter(card, 'thibaud', 'QCM À toi — Geste fait ? : Oui, c’est fait')
            else:
                atoi.ajouter_verrou(card, 'STOP SÉCURITÉ')
            qcm.answer(lot, 'q1', 'oui', run_hook=False, resume=False)
            self.assertEqual(qcm.reprendre(lot)['reprise']['etat'], 'ignoree')
            self.assertEqual(qcm._diag('gona', card)['status'], 'blocked')

    def test_ordre_chronologique_et_reprise_explicite(self):
        self.k.carte(commentaires=[('gpt5', 'Arrêtée par Thibaud depuis le chat', 6)])
        self.assertFalse(qcm._garde_geste('gona', T1))
        self.k.commenter(T1, 'thibaud', '/stop', 5)
        self.k.commenter(T1, 'gpt5', 'Je valide la reprise', 4)
        self.assertTrue(qcm._garde_geste('gona', T1))
        self.k.commenter(T1, 'thibaud', 'Non, arrête', 3)
        self.assertTrue(qcm._garde_geste('gona', T1))
        self.k.commenter(T1, 'thibaud', 'Oui, je valide la reprise.', 2)
        self.assertFalse(qcm._garde_geste('gona', T1))
        c = self.k.conn()
        self.addCleanup(c.close)
        with c:
            c.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)',
                      (T1, 'human_stop_requested', '{"human_stop":true,"by":"thibaud"}', int(time.time())))
        self.assertTrue(qcm._garde_geste('gona', T1))

    def test_motif_historique_sans_commentaire(self):
        self.k.carte(motif='Arrêtée par Thibaud depuis le chat')
        self.assertIsNone(qcm._diag_geste('gona', T1)['mode'])
        self.k.carte(kind='needs_input', motif='Arrêtée par Thibaud depuis le chat')
        self.assertIsNone(qcm._diag('gona', T1)['mode'])

    def test_question_unique_pour_action_validee_avec_geste(self):
        self.k.carte(T1)
        r = atoi.balayer()
        self.assertEqual(len(r['gestes']['cree']), 1)
        lien = self.lot_de(T1)
        self.assertEqual(lien.get('genre'), 'geste')
        self.assertTrue(lien['lot'].startswith('atoi-%s-' % T1[2:]))
        item = self.question_de(T1)
        self.assertEqual(item['question'], 'Sur ton iMac, dans Firefox : peux-tu passer le contrôle anti-robot du site pour que je termine le dossier « Externatic » ?')
        self.assertTrue(item['question'].endswith('?'))
        self.assertLessEqual(len(item['question']), atoi.MAX_Q)
        self.assertEqual(item['choices'][0]['id'], 'oui')
        self.assertTrue(item['choices'][0]['reco'])
        self.assertEqual(item['choices'][0]['label'], 'Oui, c’est fait')
        self.assertIn('Action validée par toi il y a 3 jours', item['aide'])
        self.assertIn('Où faire le geste : Sur ton iMac, dans Firefox', item['aide'])
        self.assertIn('contrôle anti-bot Cloudflare', item['aide'])
        self.assertNotIn('declenchement', json.dumps(item.get('declenchement') or {}))
        self.assertEqual(atoi.etat_carte(T1)['etat'], 'atoi')
        inv = atoi.inventaire()
        self.assertTrue(inv['ok'], inv['orphelins'])
        self.assertTrue(any(a.get('genre') == 'geste' and a['etat'] == 'atoi' for a in inv['attentes']))

    def test_rejouable_sans_doublon(self):
        self.k.carte(T1)
        atoi.balayer()
        r = atoi.balayer()
        self.assertEqual(r['gestes']['cree'], [])
        self.assertEqual(len(self.lots()), 1)
        self.assertGreaterEqual(r['gestes']['deja'], 1)

    def test_panne_technique_jamais_question(self):
        self.k.carte(T1, titre='Déposer candidature LeHibou', motif=BUDGET)
        r = atoi.balayer()
        self.assertEqual(r['gestes']['cree'], [])
        self.assertEqual(r['gestes']['technique'], [T1])
        self.assertEqual(self.lots(), [])

    def test_depot_prouve_jamais_question(self):
        self.k.carte(T1, commentaires=[('gpt5', 'Unikalo DÉPOSÉ par t_73fcc46e le 21/12 11:49 ; page « Candidature envoyée ».', 5)])
        r = atoi.balayer()
        self.assertEqual(r['gestes']['cree'], [])
        self.assertEqual(r['gestes']['depot'], [T1])
        self.assertEqual(self.lots(), [])

    def test_pas_avant_24h(self):
        self.k.carte(T1, age_h=3)
        r = atoi.balayer()
        self.assertEqual(r['gestes']['cree'], [])
        self.assertEqual(r['gestes']['recent'], [T1])
        self.assertEqual(self.lots(), [])

    def test_verrou_securite_et_arret_humain_jamais_sollicites(self):
        self.k.carte(T1, body='Carte ordinaire, rien de validé.')
        self.k.carte(T2, motif=ANTI_ROBOT, commentaires=[('mission-control', 'Arrêtée par Thibaud depuis le chat', 2)])
        atoi.ajouter_verrou(T3, 'STOP SÉCURITÉ — ne pas toucher')
        self.k.carte(T3)
        r = atoi.balayer()
        self.assertEqual(r['gestes']['cree'], [])
        self.assertEqual(r['gestes']['securite'], [T3])
        self.assertEqual(r['gestes']['arret'], [T2])
        self.assertEqual(self.lots(), [])

    def test_trois_maximum_les_plus_rentables_d_abord(self):
        self.k.carte(T1, titre='À toi — lancer : Externatic — AI Lead, Périgueux, 50–75 k€. On dépose ?', prio=5)
        self.k.carte(T2, titre='À toi — lancer : Nidec Leroy-Somer — Responsable, CDI.', prio=5)
        self.k.carte(T3, titre='À toi — lancer : Thales — Ingénieur, 45 k€.', prio=9)
        self.k.carte(T4, titre='À toi — lancer : Orano — Cheffe de projet, 60 k€.', prio=5)
        r = atoi.balayer()
        self.assertEqual(len(r['gestes']['cree']), 3)
        self.assertEqual(r['gestes']['attente'], [T2])
        ordre = sorted(r['gestes']['cree'], key=lambda x: x)
        self.assertEqual([x.split('-')[1] for x in ordre], ['11111111', '33333333', '44444444'])
        self.assertEqual(self.lot_de(T2), {})

    def test_reponse_libere_une_place_sans_reposer(self):
        for card, titre, prio in ((T1, 'À toi — lancer : Externatic — AI Lead, 50–75 k€.', 5), (T2, 'À toi — lancer : Nidec.', 5),
                                  (T3, 'À toi — lancer : Thales — Ingénieur.', 9), (T4, 'À toi — lancer : Orano — Cheffe de projet, 60 k€.', 5)):
            self.k.carte(card, titre=titre, prio=prio)
        atoi.balayer()
        cle = self.lot_de(T1)['cle']
        lot = self.lot_de(T1)['lot']
        res = qcm.answer(lot, 'q1', 'oui', run_hook=False, resume=False)
        self.assertTrue(res.get('ok'), res)
        r = atoi.balayer()
        self.assertEqual([x.split('-')[1] for x in r['gestes']['cree']], ['22222222'])
        self.assertEqual(r['gestes']['cree'], [self.lot_de(T2)['lot']])
        r2 = atoi.balayer()
        self.assertEqual(r2['gestes']['cree'], [])
        self.assertEqual(len([x for x in self.lots() if x.startswith('atoi-%s-' % T1[2:])]), 1)

        def places():
            liens = atoi._liens()
            return [v for v in liens.values() if v.get('genre') == 'geste' and v.get('etat') == 'ouvert'
                    and not qcm._complet(atoi.etat_lot(v['lot']) or {})]
        self.assertEqual(len(places()), 3)

    def test_carte_terminee_range_le_lot(self):
        self.k.carte(T1)
        atoi.balayer()
        lot = self.lot_de(T1)['lot']
        self.k.set(T1, status='done')
        r = atoi.balayer()
        self.assertIn(lot, r['gestes']['ferme'])
        self.assertEqual(atoi._liens()[self.lot_de(T1)['cle']]['etat'] if self.lot_de(T1) else 'ferme', 'ferme')
        self.assertTrue(atoi.inventaire()['ok'])

    def test_coupure_de_secours(self):
        self.k.carte(T1)
        with patch.dict(os.environ, {'GONA_MC_ATOI_GESTES': '0'}):
            r = atoi.balayer()
        self.assertEqual(r['gestes']['cree'], [])
        self.assertEqual(self.lots(), [])

    def test_question_action_verbe(self):
        self.k.carte(T1, titre='Publier IND-05 sur TikTok (version 684f22a772e0)',
                     motif="Aucune session TikTok active : redirige vers la page de connexion (QR code ou 2FA). Rien n'a été publié.")
        elig, _ = atoi.actions_avec_geste(sqlite3.connect(self.k.path), 'gona')
        q = atoi.question_geste(elig[0])[0]
        self.assertEqual(q, 'Sur ton Ryzen, ouvre ta session puis le raccourci « YouTube et TikTok ARPAGONA » du Bureau : '
                            'peux-tu connecter ton compte dans cette fenêtre pour que je puisse publier IND-05 sur TikTok ?')
        self.assertEqual(elig[0]['sujet'], 'Publier IND-05 sur TikTok')

    def test_question_publication_jamais_imac_ni_coffre(self):
        # Correction 26/12/2026 (t_7501d8a1) : la publication vit dans le Chrome social du Ryzen, pas Firefox sur l'iMac.
        self.k.carte(T1, titre='Publier GP-06 sur YouTube Shorts et TikTok (version 0bb25e3e914f)',
                     motif="Aucune session TikTok active : tiktok.com/tiktokstudio/upload redirige vers la page de connexion "
                           "(QR code ou identifiants).")
        elig, _ = atoi.actions_avec_geste(sqlite3.connect(self.k.path), 'gona')
        q, aide, _lib, _t = atoi.question_geste(elig[0])
        self.assertTrue(q.startswith('Sur ton Ryzen, ouvre ta session puis le raccourci « YouTube et TikTok ARPAGONA » du Bureau : '), q)
        self.assertIn('connecter ton compte TikTok dans cette fenêtre', q)
        self.assertNotIn('iMac', q)
        self.assertNotIn('coffre', q)
        self.assertIn('Où faire le geste : Sur ton Ryzen', aide)
        self.assertIn("pas Firefox sur l'iMac", aide)
        self.assertIn('aucun mot de passe à enregistrer dans le coffre', aide)

    def test_validation_par_reponse_qcm(self):
        # Corps sans « Validée par Thibaud » : c'est le commentaire de la réponse « Oui » de Thibaud qui fait foi.
        self.k.carte(T1, body='Carte issue du chat.', commentaires=[('thibaud', 'QCM À toi — Dépose la candidature ? : Oui, dépose', 72)])
        elig, _ = atoi.actions_avec_geste(sqlite3.connect(self.k.path), 'gona')
        self.assertEqual([e['carte'] for e in elig], [T1])

    def test_non_validee_jamais_question(self):
        self.k.carte(T1, body='Mission ordinaire, rien de validé.')
        self.k.carte(T2, body='', commentaires=[('thibaud', 'QCM À toi — Dépose ? : Non', 3)])
        r = atoi.balayer()
        self.assertEqual(r['gestes']['cree'], [])
        self.assertEqual(self.lots(), [])


if __name__ == '__main__':
    unittest.main()
