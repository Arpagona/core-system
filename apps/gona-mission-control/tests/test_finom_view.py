import sys, unittest, os, json, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import finom_client, finom_view

WALLETS = {'wallets': [{'name': 'Main', 'currency': 'EUR', 'balance': 12.5, 'actualBalance': 1234.56, 'iban': 'FR76SECRET', 'isDefault': True, 'isClosed': False},
                       {'name': 'Ancien', 'currency': 'EUR', 'balance': 9, 'isClosed': True}],
           'totalEur': {'currentBalance': 1234, 'availableBalance': 1200.5}, 'company': {'name': 'ACME SAS'}}
TX = {'transactions': [{'amount': 20.1, 'direction': 'Outgoing', 'counterpartyName': 'Fournisseur ' + 'x' * 80, 'description': 'Achat', 'status': 'Completed', 'executedAt': '2026-12-01T10:00:00Z'},
                       {'amount': 300, 'direction': 'Incoming', 'counterpartyName': 'Client', 'status': 'Processing', 'feedDate': '2026-12-02T00:00:00Z'}], 'limitReached': False}
INV = {'items': [{'number': 'F-1', 'direction': 'Outgoing', 'issueDate': '2026-12-06', 'total': 100, 'paidAmount': 0, 'paymentStatus': 'Unpaid', 'isOverdue': True, 'counterpartyName': 'Client'}], 'hasMore': False, 'partial': False}


def fake(tool, args=None):
    return {'transactions__listWallets': WALLETS, 'transactions__listTransactions': TX, 'invoicing__search_invoices': INV}[tool]


class FinomViewTests(unittest.TestCase):
    def setUp(self):
        finom_view._cache.update(t=0.0, data=None, echec_t=0.0)
        self._call = finom_client.call
        finom_client.call = fake

    def tearDown(self):
        finom_client.call = self._call

    def test_mapping_sans_iban_ni_secret(self):
        v = finom_view.vue(now=1000)
        self.assertEqual(v['etat'], 'ok')
        self.assertEqual(len(v['comptes']), 1)                     # compte fermé écarté
        self.assertEqual(v['comptes'][0]['solde_c'], 123456)
        self.assertEqual(v['total_c'], 123400)
        self.assertEqual(v['transactions'][0]['montant_c'], -2010)  # sortie négative
        self.assertEqual(v['transactions'][1]['montant_c'], 30000)
        self.assertLessEqual(len(v['transactions'][0]['tiers']), 40)
        self.assertTrue(v['factures'][0]['en_retard'])
        self.assertNotIn('FR76SECRET', json.dumps(v))
        self.assertNotIn('access_token', json.dumps(v))

    def test_cache(self):
        n = []
        finom_client.call = lambda t, a=None: (n.append(t), fake(t))[1]
        finom_view.vue(now=1000); finom_view.vue(now=1050)
        self.assertEqual(len(n), 3)                                  # 2e appel servi par le cache
        self.assertTrue(finom_view.vue(now=1050)['cache'])
        finom_view.vue(now=1000 + finom_view.TTL + 1)
        self.assertEqual(len(n), 6)

    def test_jeton_expire_echec_propre(self):
        def boom(t, a=None): raise finom_client.FinomError('expired', 'Jeton Finom expiré')
        finom_client.call = boom
        v = finom_view.vue(now=1000)
        self.assertEqual(v['etat'], 'expire'); self.assertIn('hermes mcp login finom', v['action'])
        self.assertNotIn('derniere', v)

    def test_expire_apres_succes_garde_les_dernieres_donnees(self):
        finom_view.vue(now=1000)
        def boom(t, a=None): raise finom_client.FinomError('expired', 'Jeton Finom expiré')
        finom_client.call = boom
        v = finom_view.vue(now=1000 + finom_view.TTL + 5)
        self.assertEqual(v['etat'], 'expire'); self.assertEqual(v['derniere']['etat'], 'ok')

    def test_reseau_et_exception_inattendue(self):
        finom_client.call = lambda t, a=None: (_ for _ in ()).throw(finom_client.FinomError('network', 'Finom injoignable.'))
        self.assertEqual(finom_view.vue(now=1000)['etat'], 'hors_ligne')
        finom_view._cache.update(t=0.0, data=None, echec_t=0.0)
        finom_client.call = lambda t, a=None: (_ for _ in ()).throw(ValueError('x'))
        self.assertEqual(finom_view.vue(now=2000)['etat'], 'erreur')


class FinomClientTests(unittest.TestCase):
    def test_ecriture_refusee_avant_tout_reseau(self):
        for t in ('accounting__startTaxTracking', 'accounting__stopTaxTracking', 'reward__getCashback', 'bank__searchCards'):
            with self.assertRaises(finom_client.FinomError) as cm:
                finom_client.call(t)
            self.assertEqual(cm.exception.code, 'denied')
        self.assertTrue(all(t.split('__')[1].startswith(('list', 'get', 'search', 'sum')) for t in finom_client.READ_ONLY))

    def test_pas_de_jeton(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(d + '/mcp-tokens')
            old = os.environ.get('FINOM_HERMES_HOME'); os.environ['FINOM_HERMES_HOME'] = d
            try:
                with self.assertRaises(finom_client.FinomError) as cm:
                    finom_client.refresh()
                self.assertEqual(cm.exception.code, 'no_token')
            finally:
                os.environ.pop('FINOM_HERMES_HOME') if old is None else os.environ.__setitem__('FINOM_HERMES_HOME', old)

    def test_jeton_valide_sans_refresh(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(d + '/mcp-tokens')
            with open(d + '/mcp-tokens/finom.json', 'w') as f:
                json.dump({'access_token': 'A', 'expires_at': time.time() + 3000}, f)
            os.environ['FINOM_HERMES_HOME'] = d
            try:
                self.assertEqual(finom_client.refresh(), 'A')
            finally:
                os.environ.pop('FINOM_HERMES_HOME')


if __name__ == '__main__':
    unittest.main()
