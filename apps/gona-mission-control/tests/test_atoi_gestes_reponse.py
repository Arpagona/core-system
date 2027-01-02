"""Lots « geste » : « Oui » (geste fait) fait vraiment repartir la carte bloquée capability, « Non » l'arrête proprement
(commentaire + archive), « Autre » transmet le texte ; jamais pour un arrêt humain ni un verrou de sécurité.
Aussi : refus journalisés (heure, lot, code, appareil, sans contenu), question qui dit où faire le geste (iMac Firefox),
anti-doublon (même site déjà couvert par une autre carte ouverte ; offre fermée).

Données entièrement synthétiques : base Kanban jetable, dossier QCM temporaire, CLI simulée. Aucune carte réelle.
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

T1, T2 = 't_11111111', 't_22222222'
SCHEMA = """create table tasks(id text primary key, title text, status text, assignee text, block_kind text, worker_pid integer,
  completed_at integer, result text, body text, created_at integer, priority integer);
create table task_events(id integer primary key autoincrement, task_id text, run_id integer, kind text, payload text, created_at integer);
create table task_comments(id integer primary key autoincrement, task_id text, author text, body text, created_at integer);"""

VALIDE = '# Mission bornée — décision validée dans « À toi »\n\n**Validée par Thibaud** : Oui, dépose.\n'
ANTI_ROBOT = ("Rien déposé. Garde OK, mais Hellowork (https://www.hellowork.com/fr-fr/emplois/85896238.html) renvoie un "
              "contrôle anti-bot Cloudflare « Un instant… » qui ne se lève pas. Je ne le contourne pas. Option recommandée : "
              "tu passes le contrôle une fois sur le bureau physique, je reprends alors le formulaire.")


class FauxKanban:
    """Base Kanban jetable + CLI simulée (comment / unblock / archive)."""

    def __init__(self, path):
        self.path = Path(path)
        self.appels = []
        c = self.conn(); c.executescript(SCHEMA); c.commit(); c.close()

    def conn(self):
        return sqlite3.connect(self.path, timeout=10)

    def carte(self, card=T1, titre='À toi — lancer : Externatic — AI Lead, 50–75 k€. On dépose ?', body=VALIDE,
              status='blocked', kind='capability', age_h=72, prio=5, motif=ANTI_ROBOT, commentaires=()):
        now = time.time()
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

    def statut(self, card=T1):
        c = self.conn(); r = c.execute('select status from tasks where id=?', (card,)).fetchone(); c.close()
        return r[0] if r else None

    def commentaires(self, card=T1):
        c = self.conn(); r = [x[0] for x in c.execute('select body from task_comments where task_id=? order by id', (card,))]; c.close()
        return r

    def ev(self, card, kind, payload=None):
        c = self.conn()
        c.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)',
                  (card, kind, json.dumps(payload) if payload is not None else None, int(time.time())))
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
        if self._old_rep is None:
            os.environ.pop('GONA_MC_REPONSES_DIR', None)
        else:
            os.environ['GONA_MC_REPONSES_DIR'] = self._old_rep
        self.tmp.cleanup()

    def _cli(self, *args):
        self.k.appels.append(args)
        a = list(args)
        if a[:2] == ['--board', 'gona']:
            a = a[2:]
        if a[0] == 'comment':
            c = self.k.conn()
            body = a[-1]
            author = 'mission-control'
            if '--author' in a:
                author = a[a.index('--author') + 1]
            c.execute('insert into task_comments(task_id,author,body,created_at) values(?,?,?,?)',
                      (a[1], author, body, int(time.time())))
            c.commit(); c.close()
            return
        if a[0] == 'unblock':
            card = a[1]
            self.k.set(card, status='ready')
            self.k.ev(card, 'unblocked')
            return
        if a[0] == 'archive':
            self.k.set(a[1], status='archived')
            self.k.ev(a[1], 'archived')
            return
        raise AssertionError('geste inattendu : %r' % (args,))

    def _helper(self, board, card, event):
        self.k.set(card, status='ready')

    def nb(self, geste):
        return sum(1 for x in self.k.appels if x[0] == geste or (x[0] == '--board' and len(x) > 2 and x[2] == geste))

    def lot_de(self, card=T1):
        liens = atoi._liens()
        return next((v for v in liens.values() if v.get('carte') == card and v.get('lot')), {})

    def poser_lot_geste(self, card=T1):
        """Crée la question « geste » par le vrai chemin (balayer) et rend (lot, item)."""
        r = atoi.balayer()
        self.assertEqual(len(r['gestes']['cree']), 1, r['gestes'])
        lien = self.lot_de(card)
        return lien['lot'], (atoi.etat_lot(lien['lot']) or {}).get('items', [{}])[0]


class QuestionTests(Base):
    def test_question_dit_ou_faire_le_geste_et_page(self):
        self.k.carte(T1, motif=ANTI_ROBOT)
        elig, _ = atoi.actions_avec_geste(sqlite3.connect(self.k.path), 'gona')
        q, aide, libelles, _t = atoi.question_geste(elig[0])
        self.assertTrue(q.startswith('Sur ton iMac, dans Firefox : '))
        self.assertIn('hellowork.com', q)
        self.assertIn('hellowork.com/fr-fr/emplois/85896238.html', aide)
        self.assertIn('Où faire le geste : Sur ton iMac, dans Firefox', aide)
        self.assertEqual(libelles['oui'], 'Oui, c’est fait')
        self.assertIn('arrêter', libelles['non'])

    def test_offre_fermee_jamais_question(self):
        for motif in ("L'offre est fermée : le site renvoie une erreur 410.", "Hellowork renvoie HTTP 410 Gone.",
                      "Cette offre n'est plus en ligne depuis le 26/12."):
            self.k.carte(T1, motif=motif)
            r = atoi.balayer()
            self.assertEqual(r['gestes']['cree'], [], motif)
            self.assertEqual(r['gestes']['offre_fermee'], [T1], motif)
        self.assertEqual([x for x in (self.root / 'sets').glob('*.json')], [])

    def test_anti_doublon_meme_site_couvert_par_une_autre_carte_ouverte(self):
        self.k.carte(T1, titre='À toi — lancer : Nidec Leroy-Somer — CDI.',
                     motif="Blocage : créer le compte sur lindustrie-recrute.fr (offre 841035). Contrôle anti-robot Turnstile.")
        self.k.carte(T2, titre='ARPAGONA — Débloquer les 5 candidatures déjà validées', status='running', kind='needs_input',
                     body='- Leroy-Somer : compte lindustrie-recrute.fr à créer.', motif='', age_h=2)
        r = atoi.balayer()
        self.assertEqual(r['gestes']['cree'], [])
        self.assertEqual(r['gestes']['doublon'], [T1])
        self.assertEqual([x for x in (self.root / 'sets').glob('*.json')], [])

    def test_site_different_pas_doublon(self):
        self.k.carte(T1, titre='À toi — lancer : Nidec Leroy-Somer — CDI.',
                     motif="Créer le compte sur lindustrie-recrute.fr et passer le contrôle anti-robot.")
        self.k.carte(T2, titre='Autre dossier', status='running', kind='needs_input',
                     body='Site du dossier : ottho.com.', motif='', age_h=2)
        r = atoi.balayer()
        self.assertEqual(len(r['gestes']['cree']), 1)

    def test_anti_doublon_par_nom_de_site_client(self):
        # Geste Thales/Orano : une autre carte ouverte parle déjà de Thales et Orano (sans le domaine complet).
        self.k.carte(T1, titre='Décision du compte rendu — Accord pour créer les comptes Thales et Orano',
                     motif="Les identifiants ne sont pas accessibles au profil pour jobs.orano.group et thales.wd3.myworkdayjobs.com. "
                            "Recommandation : reprendre en session interactive avec le coffre, contrôle de sécurité.")
        self.k.carte(T2, titre='ARPAGONA — Débloquer les 5 candidatures déjà validées', status='triage', kind='needs_input',
                     body='Créer les 3 comptes (lindustrie-recrute, Thales, Orano) avec le mot de passe de Thibaud.', motif='', age_h=2)
        r = atoi.balayer()
        self.assertEqual(r['gestes']['cree'], [])
        self.assertEqual(r['gestes']['doublon'], [T1])

    def test_plateforme_generique_n_est_pas_un_dossier(self):
        # TikTok est une plateforme : une autre carte qui parle de TikTok n'empêche pas la question « geste ».
        self.k.carte(T1, titre='Publier IND-05 sur TikTok (version 684f22a772e0)',
                     motif="Aucune session TikTok active : tiktok.com/tiktokstudio/upload redirige vers la page de connexion.")
        self.k.carte(T2, titre='ARPAGONA — corriger le Short ENT-04 de ce matin', motif="TikTok a refusé la légende.")
        r = atoi.balayer()
        self.assertEqual(len(r['gestes']['cree']), 1, r['gestes'])
        self.assertEqual(r['gestes']['doublon'], [])

    def test_lot_geste_porte_le_genre(self):
        self.k.carte(T1)
        lot, item = self.poser_lot_geste(T1)
        s = atoi.etat_lot(lot)
        self.assertEqual(s.get('genre'), 'geste')
        self.assertEqual(item['choices'][0]['label'], 'Oui, c’est fait')


class ReponseGesteTests(Base):
    def test_oui_fait_repartir_la_carte(self):
        self.k.carte(T1, status='blocked', kind='capability')
        lot, _ = self.poser_lot_geste(T1)
        r = qcm.answer(lot, 'q1', 'oui', run_hook=False)
        self.assertEqual(r['reprise']['etat'], 'faite', r['reprise'])
        self.assertEqual(self.k.statut(T1), 'ready')
        self.assertEqual(self.nb('unblock'), 1)
        self.assertIn('La carte repart', r['reprise']['msg'])
        self.assertTrue(any('Oui' in c or 'QCM À toi' in c for c in self.k.commentaires(T1)))

    def test_non_arrete_proprement(self):
        self.k.carte(T1, status='blocked', kind='capability')
        lot, _ = self.poser_lot_geste(T1)
        r = qcm.answer(lot, 'q1', 'non', run_hook=False)
        self.assertEqual(r['reprise']['etat'], 'faite', r['reprise'])
        self.assertEqual(self.k.statut(T1), 'archived')
        self.assertEqual(self.nb('archive'), 1)
        self.assertIn('Action arrêtée', r['reprise']['msg'])
        self.assertTrue(any('Action arrêtée proprement' in c for c in self.k.commentaires(T1)))
        # Le balayage suivant range le lot, sans reposer de question.
        atoi.balayer()
        r2 = atoi.balayer()
        self.assertEqual(r2['gestes']['cree'], [])

    def test_autre_transmet_le_texte(self):
        self.k.carte(T1, status='blocked', kind='capability')
        lot, _ = self.poser_lot_geste(T1)
        r = qcm.answer(lot, 'q1', 'autre', other='mot de passe introuvable, je te le dis', run_hook=False)
        self.assertEqual(r['reprise']['etat'], 'faite', r['reprise'])
        self.assertEqual(self.k.statut(T1), 'ready')
        self.assertEqual(self.nb('unblock'), 1)
        self.assertTrue(any('mot de passe introuvable' in c for c in self.k.commentaires(T1)), self.k.commentaires(T1))

    def test_verrou_de_securite_ne_repart_jamais(self):
        self.k.carte(T1, status='blocked', kind='capability')
        lot, _ = self.poser_lot_geste(T1)
        atoi.ajouter_verrou(T1, 'STOP SÉCURITÉ machine')
        r = qcm.answer(lot, 'q1', 'oui', run_hook=False)
        self.assertEqual(r['reprise']['etat'], 'ignoree', r['reprise'])
        self.assertEqual(self.k.statut(T1), 'blocked')
        self.assertEqual(self.nb('unblock'), 0)

    def test_arret_humain_ne_repart_jamais(self):
        self.k.carte(T1, status='blocked', kind='capability')
        lot, _ = self.poser_lot_geste(T1)
        c = self.k.conn()
        c.execute('insert into task_comments(task_id,author,body,created_at) values(?,?,?,?)',
                  (T1, 'thibaud', 'Stop, action arrêtée par Thibaud.', int(time.time())))
        c.commit(); c.close()
        r = qcm.answer(lot, 'q1', 'oui', run_hook=False)
        self.assertEqual(r['reprise']['etat'], 'ignoree', r['reprise'])
        self.assertEqual(self.k.statut(T1), 'blocked')
        self.assertEqual(self.nb('unblock'), 0)

    def test_lot_ordinaire_capability_ne_repart_toujours_pas(self):
        # Un lot NON geste (question posée par demander) ne reprend pas une carte bloquée capability.
        self.k.carte(T1, status='blocked', kind='capability')
        res = atoi.demander(T1, 'Veux-tu valider ce dossier ?', board='gona', contexte='test')
        r = qcm.answer(res['lot'], 'q1', 'oui', run_hook=False)
        self.assertEqual(r['reprise']['etat'], 'ignoree', r['reprise'])
        self.assertEqual(self.k.statut(T1), 'blocked')
        self.assertEqual(self.nb('unblock'), 0)


class RefusTests(Base):
    def test_refus_journalise_sans_contenu(self):
        self.k.carte(T1, status='blocked', kind='capability')
        lot, _ = self.poser_lot_geste(T1)
        with self.assertRaises(qcm.QcmError) as e:
            qcm.answer(lot, 'q1', 'autre', other='', appareil='Mozilla/5.0 (Android)')
        self.assertEqual(e.exception.code, 'texte_vide')
        with self.assertRaises(qcm.QcmError) as e2:
            qcm.answer('lot-inexistant', 'q1', 'oui', appareil='Mozilla/5.0 (X11; Linux)')
        self.assertEqual(e2.exception.code, 'question_inconnue')
        chemin = self.root / 'refus.jsonl'
        self.assertTrue(chemin.is_file())
        lignes = [json.loads(x) for x in chemin.read_text(encoding='utf-8').splitlines() if x.strip()]
        self.assertEqual(len(lignes), 2)
        self.assertEqual(lignes[0]['set'], lot)
        self.assertEqual(lignes[0]['code'], 'texte_vide')
        self.assertIn('Android', lignes[0]['appareil'])
        self.assertTrue(lignes[0]['ts'])
        self.assertEqual(lignes[1]['code'], 'question_inconnue')
        self.assertNotIn('mot de passe', chemin.read_text(encoding='utf-8'))

    def test_question_inconnue_garde_la_question_de_l_autre_lot(self):
        self.k.carte(T1, status='blocked', kind='capability')
        lot, _ = self.poser_lot_geste(T1)
        # Page périmée : le lot a été rangé (fermé) entre-temps.
        atoi.fermer(card=T1, motif='rangé pour test')
        with self.assertRaises(qcm.QcmError) as e:
            qcm.answer(lot, 'q1', 'oui', run_hook=False)
        self.assertEqual(e.exception.code, 'question_inconnue')
        self.assertIn('plus ouverte', str(e.exception))
        # « Oui » du lot gesture sur une carte plus bloquée capability : refus propre possible selon l'état
        self.assertEqual(self.k.statut(T1), 'blocked')

    def test_refus_invalide_sans_journal_du_contenu(self):
        with self.assertRaises(qcm.QcmError) as e:
            qcm.answer('Lot Invalide !!', 'q1', 'oui')
        self.assertEqual(e.exception.code, 'reponse_invalide')


if __name__ == '__main__':
    unittest.main()
