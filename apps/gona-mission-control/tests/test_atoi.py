"""Règle « les questions c’est uniquement dans mon atoi » : décision unique et répondable dans À toi, rien ailleurs.

Données entièrement synthétiques (base Kanban jetable, CLI simulée, dossier QCM temporaire) : aucune carte réelle,
aucun envoi, aucune réponse réelle.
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
import kanban_attente
import qcm

CARD = 't_0a0a0a0a'
CARD2 = 't_0b0b0b0b'
SCHEMA = """create table tasks(id text primary key, title text, status text, assignee text, block_kind text, worker_pid integer, completed_at integer, result text);
create table task_events(id integer primary key autoincrement, task_id text, run_id integer, kind text, payload text, created_at integer);
create table task_comments(id integer primary key autoincrement, task_id text, author text, body text, created_at integer);"""

QUESTION = 'Accord pour créer les comptes Thales et Orano ?'
CONSEQ = "Oui = je crée les deux comptes ; Non = j'abandonne."


class FauxKanban:
    def __init__(self, path):
        self.path = Path(path)
        c = self.conn(); c.executescript(SCHEMA); c.commit(); c.close()
        self.appels = []
        self.echec = None

    def conn(self):
        return sqlite3.connect(self.path, timeout=10)

    def carte(self, card=CARD, status='blocked', kind='needs_input', pid=None, events=(), commentaires=(), titre='Carte test'):
        c = self.conn()
        c.execute('delete from tasks where id=?', (card,)); c.execute('delete from task_events where task_id=?', (card,))
        c.execute('delete from task_comments where task_id=?', (card,))
        c.execute('insert into tasks(id,title,status,assignee,block_kind,worker_pid) values(?,?,?,?,?,?)',
                  (card, titre, status, 'gpt5', kind, pid))
        for k, p in events:
            c.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)',
                      (card, k, json.dumps(p) if p is not None else None, 1000))
        for body in commentaires:
            c.execute('insert into task_comments(task_id,author,body,created_at) values(?,?,?,?)', (card, 'gpt5', body, 1000))
        c.commit(); c.close()

    def set(self, card=CARD, **cols):
        c = self.conn()
        for k, v in cols.items():
            c.execute('update tasks set %s=? where id=?' % k, (v, card))
        c.commit(); c.close()

    def ev(self, card=CARD, kind='x', payload=None):
        c = self.conn()
        c.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)',
                  (card, kind, json.dumps(payload) if payload is not None else None, 1000))
        c.commit(); c.close()

    def statut(self, card=CARD):
        c = self.conn(); r = c.execute('select status from tasks where id=?', (card,)).fetchone(); c.close()
        return r[0] if r else None

    def cli(self, *args):
        self.appels.append(args)
        a = list(args)
        if a[:2] == ['--board', 'gona']:
            a = a[2:]
        if self.echec and a[0] in self.echec:
            raise RuntimeError('kanban indisponible')
        if a[0] == 'comment':
            return
        if a[0] == 'unblock':
            card = a[1]
            if self.statut(card) not in ('blocked', 'scheduled'):
                raise RuntimeError('not blocked')
            self.set(card, status='ready'); self.ev(card, 'unblocked')
            return
        raise AssertionError('geste inattendu : %r' % (args,))

    def unblocks(self):
        return [x for x in self.appels if 'unblock' in x]

    def helper(self, board, card, event):
        self.appels.append(('helper', card, event))
        if self.echec and 'helper' in self.echec:
            raise RuntimeError('assistant indisponible')
        c = self.conn(); c.row_factory = sqlite3.Row
        d = kanban_attente.diagnostic(c, card); c.close()
        if d['mode'] != 'triage' or d['event'] != event:
            raise RuntimeError('état changé')
        self.set(card, status='ready'); self.ev(card, 'promoted')


def bloquee(question=QUESTION, conseq=CONSEQ):
    return [('created', None), ('claimed', None),
            ('blocked', {'kind': 'needs_input', 'reason': question + ('\nConséquences : ' + conseq if conseq else ''), 'recurrences': 1}),
            ('heartbeat', {'note': 'x'})]


BOUCLE = [('created', None), ('claimed', None), ('blocked', {'kind': 'needs_input', 'reason': 'x ?', 'recurrences': 1}),
          ('unblocked', None), ('claimed', None),
          ('block_loop_detected', {'kind': 'needs_input', 'reason': QUESTION + '\nConséquences : ' + CONSEQ, 'recurrences': 2, 'limit': 2}),
          ('worker_result', {'exit_code': 0})]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); root = Path(self.tmp.name)
        self.root = root / 'qcm'; (self.root / 'sets').mkdir(parents=True)
        self._old_rep = os.environ.get('GONA_MC_REPONSES_DIR')
        os.environ['GONA_MC_REPONSES_DIR'] = str(root / 'reponses')
        self.k = FauxKanban(root / 'kanban.db')
        self.patches = [patch.object(qcm, 'QCM_DIR', self.root), patch.object(qcm, 'DECISIONS', self.root / 'decisions.jsonl'),
                        patch.object(qcm, '_kanban_db', lambda board: self.k.path), patch.object(qcm, '_cli', self.k.cli),
                        patch.object(qcm, '_helper_triage', self.k.helper), patch.object(atoi, 'db_path', lambda board: self.k.path)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        if self._old_rep is None: os.environ.pop('GONA_MC_REPONSES_DIR', None)
        else: os.environ['GONA_MC_REPONSES_DIR'] = self._old_rep
        self.tmp.cleanup()

    def lots(self):
        return sorted(x.name for x in (self.root / 'sets').glob('*.json'))

    def lot_de(self, card=CARD):
        liens = atoi._liens()
        return next((v for v in liens.values() if v.get('carte') == card and v.get('lot')), {})

    def repondre(self, lot, choice='oui', **kw):
        return qcm.answer(lot, 'q1', choice, **kw)


class Creation(Base):
    def test_attente_reelle_devient_une_seule_decision_dans_a_toi(self):
        self.k.carte(events=bloquee())
        out = atoi.balayer()
        self.assertEqual(len(out['cree']), 1); self.assertEqual(len(self.lots()), 1)
        lot = self.lots()[0][:-5]
        s = atoi.etat_lot(lot)
        self.assertEqual((s['card'], s['board'], s['origine'], s['source_key']), (CARD, 'gona', 'carte', atoi.cle_carte(CARD, QUESTION)))
        item = s['items'][0]
        self.assertEqual(item['question'], QUESTION); self.assertEqual(item['aide'], CONSEQ)
        self.assertEqual([c['id'] for c in item['choices']], ['oui', 'non', 'autre'])
        self.assertTrue(item['choices'][2]['other'])
        # le balayage est rejouable : aucun doublon
        out2 = atoi.balayer()
        self.assertEqual((out2['cree'], out2['deja']), ([], 1)); self.assertEqual(len(self.lots()), 1)
        inv = atoi.inventaire()
        self.assertTrue(inv['ok'], inv); self.assertEqual(inv['nb_atoi'], 1); self.assertEqual(inv['questions_ouvertes'], 1)
        self.assertEqual(inv['attentes'][0]['etat'], 'atoi')

    def test_triage_apres_boucle_needs_input_recoit_une_decision(self):
        self.k.carte(status='triage', events=BOUCLE)
        out = atoi.balayer()
        self.assertEqual(len(out['cree']), 1); self.assertEqual(atoi.inventaire()['nb_atoi'], 1)

    def test_creation_avant_mise_en_attente_puis_rattachement(self):
        # le producteur crée la décision AVANT de bloquer la carte
        r = atoi.demander(CARD, QUESTION, contexte=CONSEQ, recommandation='oui')
        self.assertTrue(r['ok']); self.assertFalse(r['deja']); self.assertTrue((self.root / 'sets' / (r['lot'] + '.json')).is_file())
        r2 = atoi.demander(CARD, QUESTION, contexte=CONSEQ)
        self.assertEqual((r2['deja'], r2['lot']), (True, r['lot']))
        # la carte se bloque ensuite (motif neutre) : le balayage rattache l'événement sans créer un 2e lot
        self.k.carte(events=bloquee(question=QUESTION))
        out = atoi.balayer()
        self.assertEqual((out['cree'], len(self.lots())), ([], 1))
        c = self.k.conn(); c.row_factory = sqlite3.Row
        self.assertEqual(atoi._liens()[r['cle']]['evenement'], kanban_attente.diagnostic(c, CARD)['event']); c.close()

    def test_refuse_une_question_sans_point_d_interrogation(self):
        with self.assertRaises(atoi.AtoiError): atoi.demander(CARD, 'Il faut choisir entre A et B')
        with self.assertRaises(atoi.AtoiError): atoi.demander('pas-une-carte', QUESTION)
        self.assertEqual(self.lots(), [])


class JamaisDeSollicitationInutile(Base):
    def test_budget_de_tour_jamais_dans_a_toi(self):
        self.k.carte(events=[('created', None), ('claimed', None),
                             ('blocked', {'kind': 'needs_input', 'reason': "Budget de tour épuisé en pleine mise en œuvre : code écrit. Reste : PR, CI, fusion. Conséquences : la reprise continue au même endroit.", 'recurrences': 1})])
        out = atoi.balayer()
        self.assertEqual((out['cree'], out['technique']), ([], [CARD])); self.assertEqual(self.lots(), [])
        self.assertEqual(atoi.inventaire()['attentes'][0]['etat'], 'technique')

    def test_blocage_technique_recuperable_et_arret_humain_non_sollicites(self):
        self.k.carte(events=[('created', None), ('blocked', {'kind': 'capability', 'reason': 'Session LinkedIn absente. Veux-tu te connecter ?'})], kind='capability')
        self.assertEqual(atoi.balayer()['cree'], [])
        self.k.carte(CARD2, events=[('created', None), ('blocked', {'kind': 'needs_input', 'reason': 'Arrêtée par Thibaud depuis le chat'})])
        out = atoi.balayer()
        self.assertEqual((out['cree'], self.lots()), ([], []))

    def test_blocage_technique_reessai_non_sollicite(self):
        self.k.carte(events=[('created', None), ('blocked', {'kind': 'needs_input', 'reason': 'Provider en erreur (timeout). Veux-tu que je réessaie ?'})])
        out = atoi.balayer()
        self.assertEqual((out['cree'], out['technique']), ([], [CARD]))
        self.k.carte(CARD, events=bloquee(question='Le quota API est-il augmenté pour ce compte ?'))
        self.assertEqual((atoi.balayer()['cree'], self.lots()), ([], []))

    def test_aucune_question_dans_la_carte_ni_dans_le_texte_neutre(self):
        self.k.carte(events=bloquee())
        atoi.balayer()
        e = atoi.etat_carte(CARD)
        self.assertEqual((e['etat'], e['lien']), ('atoi', {'view': 'pdca', 'item': 'qcm'}))
        self.assertNotIn('Thales', e['texte']); self.assertNotIn('?', e['texte'])


class VerrouSecurite(Base):
    """Colonne Sovol : arrêt de sécurité préservé, aucun mouvement proposé, aucune reprise automatique."""

    def test_carte_sovol_jamais_transformee_en_question_ni_reprise(self):
        sovol = [('created', None), ('blocked', {'kind': 'needs_input', 'reason': 'Mesure rend 12. Choisis : A) mouvement Z 10→20 mm ; B) dossier support.'}),
                 ('unblocked', None), ('claimed', None),
                 ('block_loop_detected', {'kind': 'needs_input', 'reason': 'Question : la mesure LDC rend 12. Choisis : A) mouvement Z 10→20 mm ; B) dossier support.', 'recurrences': 2, 'limit': 2})]
        self.k.carte(status='triage', events=sovol, commentaires=['STOP SÉCURITÉ : collision Z. Aucune commande machine ni reprise avant contrôle matériel.'])
        out = atoi.balayer()
        self.assertEqual((out['cree'], out['securite'], out['repris']), ([], [CARD], []))
        self.assertEqual(self.lots(), []); self.assertEqual(self.k.unblocks(), [])
        self.assertEqual(atoi.etat_carte(CARD)['etat'], 'securite')
        self.assertEqual(atoi.inventaire()['attentes'][0]['etat'], 'securite')
        # même avec un verrou déclaré, et même après plusieurs passages : rien ne bouge
        atoi.ajouter_verrou(CARD, 'collision Z — machine hors service')
        self.assertEqual(atoi.balayer()['cree'], [])
        self.assertEqual((self.k.statut(), self.k.unblocks()), ('triage', []))

    def test_verrou_declare_sans_commentaire(self):
        self.k.carte(events=bloquee(question='Puis-je relancer une impression sur la Sovol ?'))
        atoi.ajouter_verrou(CARD, 'collision Z')
        self.assertEqual(atoi.balayer()['cree'], [])
        self.assertEqual(atoi.etat_carte(CARD)['etat'], 'securite')

    def test_levee_explicite_du_stop_par_thibaud(self):
        self.k.carte(events=bloquee(question='Puis-je relancer le diagnostic ?'),
                     commentaires=['STOP SÉCURITÉ : collision Z.', 'STOP LEVÉ : contrôle matériel fait, reprise autorisée'])
        self.assertEqual(len(atoi.balayer()['cree']), 1)


class ReponseEtReprise(Base):
    def test_reponse_dans_a_toi_reprend_la_bonne_carte_une_seule_fois(self):
        self.k.carte(card=CARD, events=bloquee(question='Accord pour créer le compte Thales ?'))
        self.k.carte(card=CARD2, events=bloquee(question='Accord pour créer le compte Leroy-Somer ?'))
        atoi.balayer()
        l1, l2 = self.lot_de(CARD)['lot'], self.lot_de(CARD2)['lot']
        self.assertNotEqual(l1, l2)
        self.k.appels.clear()
        self.repondre(l1, 'oui')
        self.assertEqual([x[3] for x in self.k.unblocks()], [CARD])
        self.assertEqual((self.k.statut(CARD), self.k.statut(CARD2)), ('ready', 'blocked'))
        self.repondre(l1, 'non')
        self.assertEqual(len(self.k.unblocks()), 1)          # rejouer la réponse ne relance pas
        self.repondre(l2, 'oui')
        self.assertEqual([x[3] for x in self.k.unblocks()], [CARD, CARD2])

    def test_reponse_libre_et_choix_clairs(self):
        self.k.carte(events=bloquee())
        atoi.balayer()
        lot = self.lot_de(CARD)['lot']
        qcm.answer(lot, 'q1', 'autre', 'Oui pour Thales seulement')
        self.assertEqual(self.k.statut(CARD), 'ready')
        dec = json.loads((self.root / 'decisions.jsonl').read_text().splitlines()[-1])
        self.assertEqual((dec['type'], dec['choice'], dec['other'], dec['card']), ('qcm', 'autre', 'Oui pour Thales seulement', CARD))

    def test_rattrapage_apres_panne_entre_reponse_et_reprise(self):
        self.k.carte(events=bloquee())
        atoi.balayer()
        lot = self.lot_de(CARD)['lot']
        self.repondre(lot, 'oui', resume=False)              # réponse enregistrée, reprise pas faite (panne)
        self.assertEqual((self.k.statut(), self.k.unblocks()), ('blocked', []))
        out = atoi.balayer()                                 # redémarrage : le balayage rattrape
        self.assertEqual((len(out['repris']), self.k.statut(CARD), len(self.k.unblocks())), (1, 'ready', 1))
        out2 = atoi.balayer()
        self.assertEqual((out2['repris'], len(self.k.unblocks())), ([], 1))

    def test_rattrapage_apres_echec_de_la_reprise(self):
        self.k.carte(events=bloquee())
        atoi.balayer()
        lot = self.lot_de(CARD)['lot']
        self.k.echec = {'unblock'}
        self.repondre(lot, 'oui')
        self.assertEqual(self.k.statut(), 'blocked')
        self.k.echec = None
        out = atoi.balayer()
        self.assertEqual((len(out['repris']), self.k.statut(CARD)), (1, 'ready'))
        self.assertEqual(len(self.k.unblocks()), 2)            # 1 échec + 1 réussite, rien de plus

    def test_la_carte_qui_repart_n_efface_pas_la_duree_du_lot(self):
        self.k.carte(events=bloquee())
        atoi.balayer(); lot = self.lot_de(CARD)['lot']
        self.repondre(lot, 'oui'); self.k.set(status='done')
        out = atoi.balayer()
        self.assertEqual(qcm.snapshot()['items'], [])          # plus rien dans « À toi » pour cette carte
        self.assertEqual(len(out['ferme']), 1)                  # le lot déjà répondu est rangé, rien n'est supprimé
        self.assertTrue(qcm._complet(atoi.etat_lot(lot)))


class FermetureEtInventaire(Base):
    def test_demande_perimee_fermee_et_jamais_recreee(self):
        self.k.carte(events=bloquee(question='Vieille question devenue inutile ?'))
        atoi.balayer(); lot = self.lot_de(CARD)['lot']
        self.assertEqual(qcm.snapshot()['items'][0]['set'], lot)
        r = atoi.fermer(card=CARD, motif='question périmée (28 jours)')
        self.assertEqual(r['fermes'], [lot])
        self.assertEqual(qcm.snapshot()['items'], [])           # sort de « À toi », sans suppression
        self.assertTrue((self.root / 'sets' / (lot + '.json')).is_file())
        self.assertEqual(atoi.balayer()['cree'], [])            # jamais recréée
        self.assertEqual(atoi.inventaire()['attentes'][0]['etat'], 'ferme')

    def test_carte_fermee_sans_lot_ne_recree_aucune_question(self):
        self.k.carte(events=bloquee(question='Ancienne demande de recette ?'))
        atoi.fermer(card=CARD, motif='périmée')
        self.assertEqual((atoi.balayer()['cree'], self.lots()), ([], []))

    def test_lot_ouvert_ferme_quand_la_carte_n_attend_plus(self):
        self.k.carte(events=bloquee())
        atoi.balayer()
        self.k.set(status='done'); self.k.ev(kind='completed', payload={'summary': 'fini'})
        out = atoi.balayer()
        self.assertEqual(len(out['ferme']), 1); self.assertEqual(qcm.snapshot()['items'], [])

    def test_une_carte_arretee_par_thibaud_ne_ferme_rien_de_plus_et_ne_reprend_pas(self):
        self.k.carte(events=bloquee())
        atoi.balayer()
        self.k.set(status='blocked', block_kind='capability'); self.k.ev(kind='blocked', payload={'kind': 'capability', 'reason': 'Arrêtée par Thibaud depuis le chat'})
        self.k.set(status='archived')
        out = atoi.balayer()
        self.assertEqual((len(out['ferme']), out['repris'], self.k.unblocks()), (1, [], []))

    def test_lot_range_quand_la_carte_bloquee_passe_en_capability_ou_transient(self):
        # Cas réel : Thibaud répond dans À toi, la carte reprend, puis se bloque pour un motif technique (capability
        # ou transient). Le lot est déjà répondu : le balayage le range ET clôt le lien → inventaire ok, 0 orphelin.
        for card, kind in ((CARD, 'capability'), (CARD2, 'transient')):
            with self.subTest(kind=kind):
                self.k.carte(card, events=bloquee())
                atoi.balayer(); lot = self.lot_de(card)['lot']
                self.repondre(lot, 'oui')
                self.k.set(card, status='blocked', block_kind=kind)
                self.k.ev(card, kind='blocked', payload={'kind': kind, 'reason': 'Accès au coffre indisponible.'})
                out = atoi.balayer()
                self.assertEqual(out['ferme'], [lot])
                self.assertEqual(qcm.snapshot()['items'], [])
                lien = atoi._liens()[atoi.cle_carte(card, QUESTION)]
                self.assertEqual(lien['etat'], 'ferme')
                self.assertIn('réponse dans À toi', lien['motif'])
                inv = atoi.inventaire()
                self.assertTrue(inv['ok'], inv)
                self.assertEqual((inv['orphelins'], inv['attentes']), ([], []))
                self.assertEqual(atoi.balayer()['ferme'], [])   # rejouable, rien de plus

    def test_lien_ouvert_d_un_lot_deja_ferme_est_close_au_balayage(self):
        # Cas réel : le lot a été fermé (fichier « ferme ») mais le lien était resté « ouvert » → orphelin signalé.
        # Le balayage clôt le lien sans rien supprimer et sans répondre à la place de Thibaud.
        self.k.carte(events=bloquee())
        atoi.balayer(); lot = self.lot_de(CARD)['lot']
        self.repondre(lot, 'oui')
        self.k.set(status='done')
        atoi._fermer_lot(lot, 'carte plus en attente (statut done)')   # lot rangé, lien laissé ouvert (ancienne cause)
        self.assertFalse(atoi.inventaire()['ok'])
        out = atoi.balayer()
        self.assertEqual((out['ferme'], out['deja']), ([], 1))
        self.assertEqual(atoi._liens()[atoi.cle_carte(CARD, QUESTION)]['etat'], 'ferme')
        self.assertTrue(atoi.inventaire()['ok'])
        self.assertTrue(qcm._complet(atoi.etat_lot(lot)))               # la réponse de Thibaud est intacte

    def test_orphelin_et_doublon_signales(self):
        self.k.carte(events=bloquee())
        atoi.balayer(); lot = self.lot_de(CARD)['lot']
        inv = atoi.inventaire(); self.assertTrue(inv['ok'])
        (self.root / 'sets' / (lot + '.json')).unlink()
        inv = atoi.inventaire(); self.assertFalse(inv['ok']); self.assertTrue(inv['orphelins'])
        # doublon : deux lots ouverts pour la même carte et la même question
        self.k.carte(events=bloquee())
        self.assertEqual(atoi.balayer()['cree'], [lot])
        dup = json.loads((self.root / 'sets' / (lot + '.json')).read_text()); dup['id'] = 'atoi-doublon-1'; dup.pop('ferme', None)
        (self.root / 'sets' / 'atoi-doublon-1.json').write_text(json.dumps(dup))
        inv = atoi.inventaire()
        self.assertFalse(inv['ok']); self.assertEqual(inv['doublons'][0]['carte'], CARD)

    def test_questions_d_un_compte_rendu_marquees_origine_rapport(self):
        # une question récente de compte rendu est créée dans À toi par le même mécanisme, sans reprise (carte terminée)
        self.k.carte(status='done', events=[('created', None), ('completed', {'summary': 'ok'})], kind=None)
        r = atoi.demander(CARD, 'Envoyer le brouillon à Hugo ?', origine='rapport', ref='a6b578c4a5', contexte='Carte terminée.')
        s = atoi.etat_lot(r['lot'])
        self.assertEqual((s['origine'], s['card']), ('rapport', CARD))
        self.assertEqual(qcm.snapshot()['items'][0]['set'], r['lot'])
        self.k.appels.clear()
        qcm.answer(r['lot'], 'q1', 'oui')
        self.assertEqual((self.k.statut(), self.k.unblocks()), ('done', []))
        self.assertEqual(atoi.balayer()['ferme'], [])


class FenetreDeCourseLotNeuf(Base):
    """Essai C du 26/12/2026 (t_694aa011) : un lot neuf d'un worker encore en cours ne doit pas être fermé."""

    def test_lot_neuf_d_un_worker_en_cours_n_est_pas_ferme_et_ne_cree_pas_de_doublon(self):
        self.k.carte(status='running', kind='needs_input', events=[('created', None), ('claimed', None)])
        res = atoi.demander(CARD, QUESTION, contexte=CONSEQ)
        self.assertFalse(res['deja'])
        out = atoi.balayer()
        self.assertEqual((out['cree'], out['ferme']), ([], []))          # le lot neuf survit pendant le run
        self.assertFalse(atoi.etat_lot(res['lot']).get('ferme'))
        self.assertEqual([i['set'] for i in qcm.snapshot()['items']], [res['lot']])
        # le worker bloque ensuite avec le motif neutre qui cite son lot : aucun second lot n'est créé
        self.k.set(status='blocked', block_kind='needs_input')
        self.k.ev(kind='blocked', payload={'kind': 'needs_input', 'recurrences': 1,
                                           'reason': 'En attente de ta réponse dans À toi (lot %s)' % res['lot']})
        out2 = atoi.balayer()
        self.assertEqual(out2['cree'], [])
        self.assertEqual([i['set'] for i in qcm.snapshot()['items']], [res['lot']])

    def bloquer(self, lot, n=1):
        """Blocage natif daté de maintenant (motif neutre qui cite le lot), 2e blocage = triage."""
        kind = 'block_loop_detected' if n > 1 else 'blocked'
        self.k.set(status='triage' if n > 1 else 'blocked', block_kind='needs_input')
        self.k.ev(kind=kind, payload={'kind': 'needs_input', 'recurrences': n,
                                      'reason': 'En attente de ta réponse dans À toi (lot %s)' % lot})
        c = self.k.conn()
        c.execute('update task_events set created_at=? where id=(select max(id) from task_events)', (int(time.time()),))
        c.commit(); c.close()

    def repondre(self, lot):
        qcm.answer(lot, atoi.etat_lot(lot)['items'][0]['id'], 'oui')

    def test_deuxieme_question_dans_l_heure_attend_sa_propre_reponse(self):
        """Essai C2 : la réponse à la 1re question ne doit ni relancer la carte ni ranger la 2e question."""
        self.k.carte(status='running', kind=None, events=[('created', None), ('claimed', None)])
        lot1 = atoi.demander(CARD, QUESTION, contexte=CONSEQ)['lot']
        self.bloquer(lot1); atoi.balayer(); self.repondre(lot1)
        self.assertEqual(self.k.statut(), 'ready')
        liens = atoi._liens(); liens[atoi.cle_carte(CARD, QUESTION)]['ts'] -= 300     # lot il y a 5 min,
        atoi._ecrire(atoi._fichier_liens(), liens)
        c = self.k.conn(); c.execute("update task_events set created_at=created_at-240 where kind='blocked'")  # bloqué 1 min après
        c.commit(); c.close()
        self.k.set(status='running'); self.k.ev(kind='claimed')
        self.assertEqual(atoi.balayer()['ferme'], [lot1])               # réponse consommée : lot rangé pendant le run
        lot2 = atoi.demander(CARD, 'Peux-tu passer le contrôle du site sur ton iMac ?', contexte=CONSEQ)['lot']
        self.assertEqual(atoi.balayer()['ferme'], [])                   # la 2e question, neuve, est protégée
        self.bloquer(lot2, 2)
        out = atoi.balayer()
        self.assertEqual((out['cree'], out['repris'], out['erreurs']), ([], [], []))
        self.assertEqual(self.k.statut(), 'triage')                     # toujours en attente de Thibaud
        self.assertEqual(atoi.etat_carte(CARD)['lot'], lot2)
        self.repondre(lot2)
        self.assertEqual(self.k.statut(), 'ready')

    def test_deuxieme_question_avant_tout_balayage(self):
        """Run très court : la 2e question bloque avant que l'ancien lot soit rangé ; elle prime quand même."""
        self.k.carte(status='running', kind=None, events=[('created', None), ('claimed', None)])
        lot1 = atoi.demander(CARD, QUESTION, contexte=CONSEQ)['lot']
        self.bloquer(lot1); self.repondre(lot1)
        self.k.set(status='running'); self.k.ev(kind='claimed')
        lot2 = atoi.demander(CARD, 'Peux-tu passer le contrôle du site sur ton iMac ?', contexte=CONSEQ)['lot']
        self.bloquer(lot2, 2)
        self.assertEqual(atoi.balayer()['repris'], [])
        self.assertEqual((self.k.statut(), atoi.etat_carte(CARD)['lot']), ('triage', lot2))

    def test_reponse_donnee_avant_le_blocage_reprend_la_carte_sans_doublon(self):
        """Thibaud répond pendant que le worker tourne encore : pas de seconde question au blocage, reprise directe."""
        self.k.carte(status='running', kind=None, events=[('created', None), ('claimed', None)])
        lot = atoi.demander(CARD, QUESTION, contexte=CONSEQ)['lot']
        self.repondre(lot)
        self.assertEqual(atoi.balayer()['ferme'], [])
        self.bloquer(lot)
        out = atoi.balayer()
        self.assertEqual(out['cree'], [])
        self.assertEqual([r['lot'] for r in out['repris']], [lot])
        self.assertEqual(self.k.statut(), 'ready')

    def test_lot_deja_ferme_d_une_carte_finie_reste_range(self):
        self.k.carte(events=bloquee())
        atoi.balayer(); lot = self.lot_de(CARD)['lot']
        self.k.set(status='running')                                    # run ancien : le lien a plus d'une heure
        liens = atoi._liens(); liens[atoi.cle_carte(CARD, QUESTION)]['ts'] = int(time.time()) - 7200
        atoi._ecrire(atoi._fichier_liens(), liens)
        self.k.set(status='done'); self.k.ev(kind='completed', payload={'summary': 'fini'})
        out = atoi.balayer()
        self.assertEqual(out['ferme'], [lot])


class DeclenchementEtClotureQuestions(Base):
    def test_lot_de_carte_ne_lance_jamais_de_mission_en_double(self):
        r = atoi.demander(CARD, QUESTION)
        self.assertEqual(atoi.etat_lot(r['lot'])['items'][0]['declenchement'], {'*': {'mode': 'aucun'}})
        self.k.carte(status='done', kind=None, events=[('created', None), ('completed', {'summary': 'ok'})])
        r2 = atoi.demander(CARD, 'Envoyer le brouillon à Hugo ?', origine='rapport', ref='a6b578c4a5')
        self.assertNotIn('declenchement', atoi.etat_lot(r2['lot'])['items'][0])   # « oui » garde le déclencheur normal

    def test_question_de_compte_rendu_close_ne_revient_plus(self):
        self.k.carte(status='done', kind=None, events=[('created', None), ('completed', {'summary': 'ok'})])
        atoi.fermer_question(CARD, 'a6b578c4a5', 'remplacée par une version plus récente')
        c = atoi.questions_closes(CARD)
        self.assertEqual((c['toutes'], c['cles']), (False, {'a6b578c4a5'}))
        with self.assertRaises(atoi.AtoiError):
            atoi.demander(CARD, 'Envoyer le brouillon à Hugo ?', origine='rapport', ref='a6b578c4a5')
        # une carte entière close masque toutes ses questions de compte rendu
        self.k.carte(CARD2, status='done', kind=None, events=[('created', None)])
        atoi.fermer(card=CARD2, motif='périmée')
        self.assertTrue(atoi.questions_closes(CARD2)['toutes'])


RESULTAT_QUESTION = "## Décisions\n- Envoyer le brouillon à Hugo ?\n  - Oui : envoi immédiat.\n  - Non : on garde le brouillon.\n"


class QuestionsDeComptesRendus(Base):
    def _result(self, card=CARD, texte=RESULTAT_QUESTION, jours=0):
        c = self.k.conn()
        c.execute("update tasks set result=?, completed_at=? where id=?", (texte, int(time.time()) - jours * 86400, card))
        c.commit(); c.close()

    def test_question_recente_d_un_compte_rendu_devient_une_decision_unique(self):
        self.k.carte(status='done', kind=None, events=[('created', None)], titre='Compte rendu Hugo')
        self._result()
        out = atoi.balayer()
        self.assertEqual(len(out['rapports']['cree']), 1); self.assertEqual(len(self.lots()), 1)
        s = atoi.etat_lot(out['rapports']['cree'][0])
        self.assertEqual((s['card'], s['origine']), (CARD, 'rapport'))
        self.assertEqual(s['items'][0]['question'], 'Envoyer le brouillon à Hugo ?')
        self.assertNotIn('declenchement', s['items'][0])      # « oui » garde le déclencheur normal d’une décision
        items = qcm.snapshot()['items']
        self.assertEqual([(i['set'], i['card']) for i in items], [(out['rapports']['cree'][0], CARD)])
        inv = atoi.inventaire()
        self.assertTrue(inv['ok'], inv); self.assertEqual([r['etat'] for r in inv['rapports']], ['atoi'])
        self.assertEqual(atoi.balayer()['rapports']['cree'], [])   # rejouable, aucun doublon

    def test_question_ancienne_ou_close_ne_revient_jamais(self):
        self.k.carte(status='done', kind=None, events=[('created', None)])
        self._result(jours=9)
        self.assertEqual(atoi.balayer()['rapports']['cree'], [])
        self._result(jours=0)
        atoi.fermer_question(CARD, 'c807f5e158', 'périmée')
        self.assertEqual(atoi.balayer()['rapports']['cree'], [])
        self.assertEqual(atoi.inventaire()['rapports'][0]['etat'], 'ferme')

    def test_question_deja_repondue_dans_la_fiche_ou_dans_a_toi_non_reposee(self):
        self.k.carte(status='done', kind=None, events=[('created', None)])
        self._result()
        rep = self.root / 'reponses'; rep.mkdir()
        (rep / (CARD + '.json')).write_text(json.dumps({'answers': {'c807f5e158': {'choice': 'oui', 'label': 'Oui'}}}))
        with patch.dict(os.environ, {'GONA_MC_REPONSES_DIR': str(rep)}):
            self.assertEqual(atoi.balayer()['rapports']['cree'], [])
            self.assertEqual(atoi.inventaire()['rapports'][0]['etat'], 'ferme')

    def test_question_de_compte_rendu_repondue_dans_a_toi(self):
        self.k.carte(status='done', kind=None, events=[('created', None)])
        self._result()
        lot = atoi.balayer()['rapports']['cree'][0]
        self.k.appels.clear()
        qcm.answer(lot, 'q1', 'oui')
        self.assertEqual((self.k.statut(), self.k.unblocks()), ('done', []))   # carte terminée : jamais relancée
        inv = atoi.inventaire()
        self.assertTrue(inv['ok']); self.assertEqual(inv['rapports'][0]['etat'], 'repondu')
        self.assertEqual(atoi.balayer()['rapports']['cree'], [])


class LigneDeCommande(Base):
    def test_lecture_courte_sans_perdre_la_fin(self):
        long = 'Conserver le dossier ' * 6 + 'sans publier'
        lot = atoi.demander(CARD, QUESTION, libelles={'oui': long}, genre='geste')['lot']
        item = qcm.snapshot()['items'][0]
        self.assertNotIn(CARD, item['titre'])
        self.assertEqual(item['genre'], 'geste')
        self.assertEqual(item['choices'][0]['label'], long)
        qcm.answer(lot, 'q1', 'autre', other='note privée', comment=False, resume=False, run_hook=False)
        h = qcm.snapshot()['historique']
        self.assertEqual(h[0]['question'], QUESTION)
        self.assertNotIn('note privée', str(h))
        with self.assertRaises(atoi.AtoiError):
            atoi._choix_par_defaut(libelles={'non': long * 3})
        self.assertNotEqual(atoi.main(['demander', '--carte', CARD, '--question', 'Valider ' + CARD + ' ?']), 0)

    def test_cli_demander_puis_balayer(self):
        atoi.main(['demander', '--carte', CARD, '--question', QUESTION, '--contexte', CONSEQ, '--reco', 'oui',
                   '--choix-oui', "J'ai enregistré les accès, tu peux créer les comptes", '--choix-non', 'Non, abandonner'])
        s = json.loads(next((self.root / 'sets').glob('*.json')).read_text())
        ch = s['items'][0]['choices']
        self.assertEqual((ch[0]['label'], ch[0]['reco'], ch[1]['label'], ch[1]['reco']), ("J'ai enregistré les accès, tu peux créer les comptes", True, 'Non, abandonner', False))
        self.k.carte(events=bloquee())
        self.assertEqual(len(atoi.balayer()['cree']), 0)             # déjà créée par le producteur
        self.assertNotEqual(atoi.main(['demander', '--carte', CARD, '--question', 'Sans point interrogation']), 0)
        self.assertEqual(atoi.main(['inventaire']), 0)
        self.assertEqual(atoi.main(['demander', '--carte', CARD, '--question', 'Une autre question ?', '--titre-carte', 'Essai']), 0)


if __name__ == '__main__':
    unittest.main()
