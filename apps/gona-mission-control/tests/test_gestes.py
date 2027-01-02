import json, sys, tempfile, unittest, sqlite3
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import gestes
from pdca import Pdca

def carte(i, body, status='blocked', kind='needs_input', prio=5, tenant=None, titre=None):
    return {'id': i, 'title': titre or 'Carte ' + i, 'status': status, 'block_kind': kind, 'priority': prio, 'tenant': tenant, 'body': body}

CARTES = [
    carte('t_00000001', 'Contexte : @maison\nDurée : 2 min\nGeste : lancer hermes mcp login finom', titre='Finom MCP'),
    carte('t_00000002', 'Contexte : @Téléphone\nDurée : 10 min', prio=9, tenant='arpagona'),
    carte('t_00000003', 'Contexte : @ordi\nDurée : 1h30', prio=5, tenant='lab3d'),
    carte('t_00000004', 'Contexte : @atelier\nDurée : 20 min', prio=5),
    carte('t_00000005', 'Contexte : @maison\nDurée : 15 min', prio=5),
    carte('t_00000006', 'Contexte : @maison', status='done', kind=None),        # terminée : pas un geste
    carte('t_00000007', 'Prochaine action : décider', status='ready'),           # projet en attente sans Contexte : pas un geste
    carte('t_00000008', 'Contexte : @maison', status='ready', kind=None),        # pas en attente de Thibaud
    carte('t_00000009', 'Contexte : @maisson\nDurée : 5 min'),                  # faute de frappe : visible, à corriger
    carte('t_0000000a', 'Contexte : @telephone\nDurée : 3 min', status='ready', kind='needs_input', prio=1, tenant='prof'),
]


class GestesTests(unittest.TestCase):
    def test_contexte_et_duree(self):
        self.assertEqual([gestes.contexte(x) for x in ('@maison', '@Téléphone', '@telephone', 'ordi', '', None, '@zzz')],
                         ['@maison', '@téléphone', '@téléphone', '@ordi', None, None, '@à-classer'])
        self.assertEqual([gestes.minutes(x) for x in ('2 min', '1 h', '1h30', '45min', '30 s', '', 'bientôt')], [2, 60, 90, 45, 1, None, None])
        self.assertEqual([gestes.duree_texte(x) for x in (None, 2, 60, 90)], ['durée à estimer', '2 min', '1 h', '1 h 30'])

    def test_qui_est_un_geste(self):
        ids = [g['id'] for g in map(gestes.geste_de, CARTES) if g]
        self.assertEqual(ids, ['t_00000001', 't_00000002', 't_00000003', 't_00000004', 't_00000005', 't_00000009', 't_0000000a'])

    def test_groupes_par_contexte_tries(self):
        s = gestes.snapshot(CARTES)
        self.assertEqual(s['total'], 7)
        self.assertEqual([g['contexte'] for g in s['groupes']], ['@maison', '@ordi', '@téléphone', '@atelier', '@à-classer'])
        maison = s['groupes'][0]
        self.assertEqual([g['id'] for g in maison['gestes']], ['t_00000001', 't_00000005'])    # priorité égale : le plus court d'abord
        self.assertEqual(maison['minutes'], 17)
        self.assertEqual(maison['gestes'][0]['geste'], 'lancer hermes mcp login finom')
        self.assertEqual(s['groupes'][2]['gestes'][0]['id'], 't_00000002')                     # priorité 9 devant

    def test_groupes_vides_gardes(self):
        s = gestes.snapshot([])
        self.assertEqual((s['total'], [g['contexte'] for g in s['groupes']]), (0, list(gestes.CONTEXTES)))

    def test_brief_trois_au_plus_tries_par_contexte(self):
        choisis, reste = gestes.du_jour(CARTES)
        self.assertEqual(len(choisis), 3)
        self.assertEqual(reste, 4)
        ordre = [g['contexte'] for g in choisis]
        self.assertEqual(ordre, sorted(ordre, key=list(gestes.CONTEXTES + (gestes.A_CLASSER,)).index))
        self.assertIn('t_00000002', [g['id'] for g in choisis])                                # le plus prioritaire est dedans
        txt = '\n'.join(gestes.texte_brief(CARTES))
        self.assertEqual(txt.count('\n- '), 3)
        self.assertIn('+ 4 autres', txt)
        self.assertIn('Aucun geste en attente', '\n'.join(gestes.texte_brief([])))

    def test_notification_maison(self):
        t = gestes.texte_contexte(CARTES, '@maison')
        self.assertTrue(t.startswith('2 gestes @maison : lancer hermes mcp login finom (2 min) ; '))
        self.assertEqual(gestes.texte_contexte(CARTES[1:2], '@maison'), '')

    def test_surcharge_pdca_json(self):
        c = carte('t_0000000b', '', titre='Finom MCP')
        sur = {'t_0000000b': {'contexte': '@maison', 'duree': '2 min', 'geste': 'lancer hermes mcp login finom'}}
        self.assertIsNone(gestes.geste_de(c))
        g = gestes.geste_de(c, sur)
        self.assertEqual((g['contexte'], g['duree'], g['geste']), ('@maison', '2 min', 'lancer hermes mcp login finom'))
        c2 = carte('t_0000000b', 'Contexte : @ordi', titre='Finom MCP')       # le corps l'emporte champ par champ
        g2 = gestes.geste_de(c2, sur)
        self.assertEqual((g2['contexte'], g2['duree']), ('@ordi', '2 min'))
        self.assertIsNone(gestes.geste_de(carte('t_0000000b', '', status='done', kind=None), sur))   # jamais un geste sans attente de Thibaud
        self.assertIsNone(gestes.geste_de(carte('t_0000000b', '', status='ready', kind=None), sur))
        self.assertEqual(gestes.snapshot([c], sur)['total'], 1)
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'pdca.json'
            f.write_text(json.dumps({'domaines': {}, 'gestes': sur}))
            self.assertEqual(gestes.surcharges_depuis_fichier(f), sur)
            f.write_text('illisible')
            self.assertEqual(gestes.surcharges_depuis_fichier(f), {})

    def test_decisions_hors_gestes(self):
        d = gestes.decisions(CARTES + [carte('t_0000000c', 'Prochaine action : Fixer la date (30 min)\nDécision attendue : aucune', status='ready', prio=9, tenant='prof'),
                                       carte('t_0000000d', '', status='review', kind=None, prio=3)])
        self.assertEqual([x['id'] for x in d], ['t_0000000c', 't_00000007', 't_0000000d'])
        self.assertEqual(d[0]['quoi'], 'Fixer la date (30 min)')
        self.assertEqual(d[1]['quoi'], 'décider')
        self.assertEqual(d[2]['statut'], 'review')
        self.assertFalse({'t_00000001', 't_00000006'} & {x['id'] for x in d})      # gestes et terminées exclus
        self.assertIn('decisions', gestes.snapshot(CARTES))

    def test_lecture_seule_db(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'k.db'
            c = sqlite3.connect(f)
            c.execute('create table tasks (id text, title text, status text, priority int, tenant text, body text, block_kind text)')
            c.execute("insert into tasks values ('t_00000001','Finom','blocked',5,null,'Contexte : @maison\nDurée : 2 min','needs_input')")
            c.commit(); c.close()
            cartes = gestes.cartes_depuis_db(f)
            self.assertEqual(gestes.snapshot(cartes)['total'], 1)
            with self.assertRaises(sqlite3.OperationalError):
                sqlite3.connect(f.resolve().as_uri() + '?mode=ro', uri=True).execute("insert into tasks (id) values ('x')")

    def test_mouvement_du_projet_cette_semaine(self):
        today = __import__('datetime').date(2026, 12, 8)
        cartes = {'t_00000010': carte('t_00000010', '', status='ready', kind='needs_input', tenant='prof', titre='Choisir le fournisseur'),
                  't_00000011': carte('t_00000011', '', status='ready', kind=None, tenant='prof')}
        conf = {'version': 2, 'domaines': {'prof': {'nom': 'Prof', 'tenant': 'prof', 'projets': [
            {'id': 'bloque', 'nom': 'B', 'carte': 't_00000010', 'suite': [{'action': 'x'}]},
            {'id': 'retard', 'nom': 'R', 'suite': [{'action': 'y', 'echeance': '2026-12-05'}], 'suivi': {'dernier_fait': {'date': '2026-12-07', 'texte': 'fait'}}},
            {'id': 'bouge', 'nom': 'M', 'carte': 't_00000011', 'suite': [{'action': 'z', 'echeance': '2026-12-20'}], 'suivi': {'dernier_fait': {'date': '2026-12-07', 'texte': 'Devis envoyé'}}},
            {'id': 'journal', 'nom': 'J', 'suite': [], 'suivi': {'journal': [{'ts': '2026-12-03T10:00:00+01:00'}]}},
            {'id': 'ancien', 'nom': 'A', 'suite': [], 'suivi': {'dernier_fait': {'date': '2026-11-20', 'texte': 'vieux'}}},
            {'id': 'rien', 'nom': 'N', 'suite': []}]}}}
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'pdca.json'; f.write_text(json.dumps(conf))
            s = Pdca(f, card=cartes.get, cards=lambda: list(cartes.values())).snapshot(__import__('datetime').datetime(2026, 12, 8, 9, tzinfo=__import__('pdca').TZ))
        m = {p['id']: p['mouvement'] for p in s['domaines']['prof']['projets']}
        self.assertEqual({k: v['etat'] for k, v in m.items()}, {'bloque': 'bloque', 'retard': 'bloque', 'bouge': 'bouge', 'journal': 'bouge', 'ancien': 'calme', 'rien': 'calme'})
        self.assertIn('Choisir le fournisseur', m['bloque']['raison'])
        self.assertIn('2026-12-05', m['retard']['raison'])
        self.assertEqual(m['bouge']['raison'], 'Devis envoyé')
        self.assertEqual((m['ancien']['raison'], m['rien']['raison']), ('rien depuis le 2026-11-20', 'aucune trace'))

    def test_pdca_expose_gestes_et_survit_a_une_panne(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'pdca.json'
            f.write_text(json.dumps({'version': 2, 'domaines': {'prof': {'nom': 'Prof', 'tenant': 'prof', 'projets': [{'id': 'a', 'nom': 'A', 'suite': [{'action': 'Faire A'}]}]}}}))
            s = Pdca(f, cards=lambda: CARTES).snapshot()
            self.assertEqual(s['gestes']['total'], 7)
            self.assertEqual(s['domaines']['prof']['projets'][0]['prochaine']['action'], 'Faire A')
            def casse():
                raise RuntimeError('kanban illisible')
            s2 = Pdca(f, cards=casse).snapshot()
            self.assertEqual(s2['gestes']['total'], 0)
            self.assertIn('erreur', s2['gestes'])
            self.assertEqual(s2['domaines']['prof']['projets'][0]['prochaine']['action'], 'Faire A')


if __name__ == '__main__':
    unittest.main()
