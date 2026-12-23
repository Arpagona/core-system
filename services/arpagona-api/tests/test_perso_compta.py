import json, sqlite3, sys, tempfile, unittest, zlib, re
from datetime import date, timedelta
from pathlib import Path
from xml.dom import minidom
from arpagona_api import compta
from arpagona_api.compta import Compta, ComptaError
from entites_test import installer as _installer_entites
_installer_entites()

DEMAIN = [date(2026, 12, 3)]


def pdf_texte(data):
    """Texte brut des flux PDF (non compressés après décompression) : suffit pour chercher les mentions légales."""
    out = b''
    for m in re.finditer(rb'stream\n(.*?)\nendstream', data, re.S):
        try:
            out += zlib.decompress(m.group(1))
        except zlib.error:
            pass
    return out.decode('cp1252', 'replace').replace('\\(', '(').replace('\\)', ')')


PROFIL_OK = {'forme': 'ei', 'nom': 'Test Prénom', 'siren': '123456782', 'adresse': '1 rue Test', 'cp': '16000', 'ville': 'Test',
             'tva_regime': 'assujetti', 'tva_intra': 'FR11123456782', 'email': 'e@example.invalid'}


class ComptaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.c = Compta(Path(self.tmp.name) / 'compta', today=lambda: DEMAIN[0], git=False)
        DEMAIN[0] = date(2026, 12, 3)

    def tearDown(self):
        self.tmp.cleanup()

    def pret(self, e='lab3d', **kw):
        self.c.set_profil(e, dict(PROFIL_OK, **kw))
        self.c.confirmer_profil(e)

    def client(self, e='lab3d', kind='pro', **kw):
        return self.c.save_client(e, dict({'name': 'Client Test', 'kind': kind, 'address': '2 rue X', 'cp': '16000', 'ville': 'V', 'siren': '987654321'}, **kw))

    def facture(self, e='lab3d', ht='100', cl=None, tva='20'):
        cl = cl or self.client(e)
        return self.c.save_doc(e, {'type': 'facture', 'client_id': cl['id'], 'lines': [{'desc': 'Prestation', 'qty': '1', 'pu_ht': ht, 'tva': tva}]})

    # --- numérotation
    def test_numerotation_continue_a_l_emission_seulement(self):
        self.pret()
        a, b, c = self.facture(), self.facture(), self.facture()
        self.assertIsNone(a['number'])                       # brouillon : pas de numéro
        n1 = self.c.emettre('lab3d', b['id'])['number']      # l'ordre d'émission fait le numéro, pas l'ordre de création
        n2 = self.c.emettre('lab3d', a['id'])['number']
        self.assertEqual((n1, n2), ('FA-L3D-2026-0001', 'FA-L3D-2026-0002'))
        self.c.supprimer_brouillon('lab3d', c['id'])         # brouillon supprimé : aucun trou
        n3 = self.c.emettre('lab3d', self.facture()['id'])['number']
        self.assertEqual(n3, 'FA-L3D-2026-0003')
        self.assertTrue(self.c.controle('lab3d')['ok'])

    def test_echec_d_emission_ne_consomme_aucun_numero(self):
        self.pret()
        cl = self.client(address='')
        f = self.facture(cl=cl)
        with self.assertRaises(ComptaError):
            self.c.emettre('lab3d', f['id'])
        self.c.save_client('lab3d', {'id': cl['id'], 'name': 'Client Test', 'kind': 'pro', 'address': '2 rue X', 'siren': '987654321'})
        self.assertEqual(self.c.emettre('lab3d', f['id'])['number'], 'FA-L3D-2026-0001')

    def test_nouvelle_annee_repart_a_un_et_ordre_chronologique(self):
        self.pret()
        self.c.emettre('lab3d', self.facture()['id'])
        DEMAIN[0] = date(2027, 1, 4)
        self.assertEqual(self.c.emettre('lab3d', self.facture()['id'])['number'], 'FA-L3D-2027-0001')
        DEMAIN[0] = date(2026, 12, 30)                       # date antérieure à la dernière pièce de la série : refusée
        with self.assertRaises(ComptaError) as e:
            self.c.emettre('lab3d', self.facture()['id'])
        self.assertIn('chronologique', str(e.exception))

    # --- inaltérabilité
    def test_facture_emise_verrouillee_meme_par_sql(self):
        self.pret()
        f = self.c.emettre('lab3d', self.facture()['id'])
        with self.assertRaises(ComptaError):
            self.c.save_doc('lab3d', {'type': 'facture', 'id': f['id'], 'lines': []})
        con = sqlite3.connect(str(Path(self.tmp.name) / 'compta/lab3d/compta.db'))
        for sql in ("UPDATE docs SET ttc_c=1 WHERE id=%d" % f['id'], "DELETE FROM docs WHERE id=%d" % f['id'],
                    "UPDATE events SET action='x'", "DELETE FROM events", "DELETE FROM seq"):
            with self.assertRaises(sqlite3.DatabaseError, msg=sql):
                con.execute(sql)
        self.assertEqual(self.c.document('lab3d', f['id'])['status'], 'emise')

    def test_controle_detecte_une_alteration_ou_un_trou(self):
        self.pret()
        f = self.c.emettre('lab3d', self.facture()['id'])
        g = self.c.emettre('lab3d', self.facture()['id'])
        con = sqlite3.connect(str(Path(self.tmp.name) / 'compta/lab3d/compta.db'), isolation_level=None)
        con.execute('DROP TRIGGER docs_no_update_locked')    # attaque : on retire la protection puis on triche
        con.execute("UPDATE docs SET ht_c=1 WHERE id=%d" % f['id'])
        con.execute("UPDATE docs SET number='FA-L3D-2026-0007' WHERE id=%d" % g['id'])
        r = self.c.controle('lab3d')
        self.assertFalse(r['ok'])
        self.assertTrue(any('Empreinte' in p for p in r['problemes']))
        self.assertTrue(any('Trou' in p for p in r['problemes']))

    def test_avoir_total_partiel_et_plafond(self):
        self.pret()
        f = self.c.emettre('lab3d', self.facture(ht='100')['id'])      # 120 TTC
        with self.assertRaises(ComptaError):
            self.c.avoir('lab3d', f['id'], '')                         # motif obligatoire
        a1 = self.c.avoir('lab3d', f['id'], 'Remise commerciale', [{'desc': 'Remise', 'qty': '1', 'pu_ht': '25', 'tva': '20'}])
        self.assertEqual((a1['number'], a1['ttc_c'], a1['ref_number']), ('AV-L3D-2026-0001', -3000, f['number']))
        self.assertEqual(self.c.document('lab3d', f['id'])['solde_c'], 9000)
        with self.assertRaises(ComptaError):                           # 2e avoir total > reste
            self.c.avoir('lab3d', f['id'], 'Erreur', [{'desc': 'x', 'qty': '1', 'pu_ht': '100', 'tva': '20'}])
        a2 = self.c.avoir('lab3d', f['id'], 'Annulation du solde', [{'desc': 'Solde', 'qty': '1', 'pu_ht': '75', 'tva': '20'}])
        self.assertEqual(self.c.document('lab3d', f['id'])['statut_paiement'], 'payee')
        self.assertEqual(a2['number'], 'AV-L3D-2026-0002')
        self.assertTrue(self.c.controle('lab3d')['ok'])

    # --- devis -> facture
    def test_taux_de_tva_stockes_en_clair(self):
        self.pret()
        d = self.c.save_doc('lab3d', {'type': 'facture', 'client_id': self.client()['id'], 'lines': [
            {'desc': 'a', 'qty': '1', 'pu_ht': '10', 'tva': '20'}, {'desc': 'b', 'qty': '1', 'pu_ht': '10', 'tva': '10'},
            {'desc': 'c', 'qty': '1', 'pu_ht': '10', 'tva': '5,5'}, {'desc': 'd', 'qty': '1', 'pu_ht': '10', 'tva': '0'}]})
        self.assertEqual([l['tva'] for l in d['lines']], ['20', '10', '5.5', '0'])
        with self.assertRaises(ComptaError):
            self.c.save_doc('lab3d', {'type': 'facture', 'lines': [{'desc': 'x', 'qty': '1', 'pu_ht': '1', 'tva': '7'}]})

    def test_devis_vers_facture(self):
        self.pret()
        cl = self.client()
        q = self.c.save_doc('lab3d', {'type': 'devis', 'client_id': cl['id'], 'delay_text': '2 semaines', 'lines': [{'desc': 'Étude', 'qty': '2', 'pu_ht': '300', 'tva': '20'}]})
        with self.assertRaises(ComptaError):                          # pas encore accepté
            self.c.convertir('lab3d', q['id'])
        q = self.c.devis_statut('lab3d', q['id'], 'envoye')
        self.assertEqual(q['number'], 'DE-L3D-2026-0001')
        with self.assertRaises(ComptaError):                          # devis envoyé : contenu figé
            self.c.save_doc('lab3d', {'type': 'devis', 'id': q['id'], 'lines': []})
        self.c.devis_statut('lab3d', q['id'], 'accepte')
        f = self.c.convertir('lab3d', q['id'])
        self.assertEqual((f['status'], f['ttc_c'], f['ref_number']), ('brouillon', 72000, q['number']))
        with self.assertRaises(ComptaError):                          # pas deux fois
            self.c.convertir('lab3d', q['id'])
        e = self.c.emettre('lab3d', f['id'])
        self.assertEqual(e['number'], 'FA-L3D-2026-0001')
        self.assertEqual(e['due_date'], '2027-01-02')                 # 30 jours par défaut

    def test_devis_refuse_ne_se_convertit_pas(self):
        self.pret()
        q = self.c.save_doc('lab3d', {'type': 'devis', 'client_id': self.client()['id'], 'delay_text': '1 sem', 'lines': [{'desc': 'x', 'qty': '1', 'pu_ht': '10', 'tva': '20'}]})
        self.c.devis_statut('lab3d', q['id'], 'envoye'); self.c.devis_statut('lab3d', q['id'], 'refuse')
        with self.assertRaises(ComptaError):
            self.c.convertir('lab3d', q['id'])

    # --- profil, TVA, mentions
    def test_emission_refusee_sans_profil_confirme(self):
        f = self.facture()
        with self.assertRaises(ComptaError) as e:
            self.c.emettre('lab3d', f['id'])
        self.assertIn('émetteur', str(e.exception))
        self.c.set_profil('lab3d', PROFIL_OK)
        with self.assertRaises(ComptaError):                          # saisi mais pas confirmé
            self.c.emettre('lab3d', f['id'])
        self.c.confirmer_profil('lab3d')
        self.assertTrue(self.c.emettre('lab3d', f['id'])['locked'])

    def test_tva_assujetti_exige_numero_et_franchise_force_zero(self):
        self.c.set_profil('lab3d', dict(PROFIL_OK, tva_intra=''))
        with self.assertRaises(ComptaError) as e:
            self.c.confirmer_profil('lab3d')
        self.assertIn('TVA', str(e.exception))
        self.pret(tva_regime='franchise', tva_intra='')
        f = self.facture(tva='20')                                    # le taux demandé est ignoré en franchise
        self.assertEqual((f['tva_c'], f['ttc_c']), (0, 10000))
        e = self.c.emettre('lab3d', f['id'])
        txt = pdf_texte(self.c.pdf('lab3d', e['id']))
        self.assertIn('TVA non applicable, article 293 B du CGI', txt)
        self.assertIn('Entrepreneur individuel (EI)', txt)

    def test_mentions_obligatoires_du_pdf(self):
        self.pret()
        e = self.c.emettre('lab3d', self.facture()['id'])
        txt = pdf_texte(self.c.pdf('lab3d', e['id']))
        for m in ('FACTURE', 'FA-L3D-2026-0001', "Date d'émission : 03/12/2026", 'Date de la prestation', "Date d'échéance : 02/01/2027",
                  'SIREN : 123456782', 'TVA intracommunautaire : FR11123456782', 'Nature de l', 'Prestation de services', 'Total HT', 'Total TTC',
                  'Escompte pour paiement anticipé : néant', 'Pénalités de retard', "Indemnité forfaitaire de 40", 'SIREN : 987654321'):
            self.assertIn(m, txt, m)
        self.assertEqual(self.c.pdf('lab3d', e['id']), self.c.pdf('lab3d', e['id']))    # déterministe

    def test_client_particulier_pas_d_indemnite_40_mais_garantie_pour_les_biens(self):
        self.pret()
        cl = self.client(kind='particulier', siren='')
        f = self.c.save_doc('lab3d', {'type': 'facture', 'client_id': cl['id'], 'lines': [{'desc': 'Objet imprimé', 'qty': '1', 'pu_ht': '50', 'tva': '20', 'kind': 'bien'}]})
        txt = pdf_texte(self.c.pdf('lab3d', self.c.emettre('lab3d', f['id'])['id']))
        self.assertNotIn("Indemnité forfaitaire de 40", txt)
        self.assertIn('Garantie légale de conformité de 2 ans', txt)
        self.assertIn('Livraison de biens', txt)

    def test_facturx_xml_bien_forme(self):
        self.pret()
        e = self.c.emettre('lab3d', self.facture(ht='150')['id'])
        x = self.c.facturx_xml('lab3d', e['id'])
        minidom.parseString(x.encode())
        for m in ('urn:cen.eu:en16931:2017', '<ram:TypeCode>380</ram:TypeCode>', 'FA-L3D-2026-0001', '<ram:GrandTotalAmount>180.00', 'schemeID="0002"'):
            self.assertIn(m, x)
        pdf = self.c.pdf('lab3d', e['id'], facturx=True)
        self.assertIn(b'factur-x.xml', pdf); self.assertIn(b'/AFRelationship /Alternative', pdf)
        av = self.c.avoir('lab3d', e['id'], 'Test')
        self.assertIn('<ram:TypeCode>381</ram:TypeCode>', self.c.facturx_xml('lab3d', av['id']))
        with self.assertRaises(ComptaError):
            self.c.facturx_xml('lab3d', self.c.save_doc('lab3d', {'type': 'devis', 'lines': []})['id'])

    # --- encaissements et couleurs
    def test_paiements_solde_et_ajout_seul(self):
        self.pret()
        f = self.c.emettre('lab3d', self.facture(ht='100')['id'])      # 120 TTC
        with self.assertRaises(ComptaError):
            self.c.paiement('lab3d', f['id'], '200')                   # > solde
        r = self.c.paiement('lab3d', f['id'], '50', mode='cheque')
        self.assertEqual((r['statut_paiement'], r['solde_c']), ('partielle', 7000))
        r = self.c.paiement('lab3d', f['id'], '70')
        self.assertEqual(r['statut_paiement'], 'payee')
        r = self.c.annuler_paiement('lab3d', r['paiements'][-1]['id'], 'chèque rejeté')
        self.assertEqual(r['statut_paiement'], 'partielle')
        with self.assertRaises(ComptaError):                           # déjà annulé
            self.c.annuler_paiement('lab3d', r['paiements'][1]['id'], 'encore')
        csv_ = self.c.recettes_csv('lab3d')
        self.assertIn('cheque', csv_); self.assertIn(f['number'], csv_)
        self.assertEqual(self.c.tableau('lab3d')['ca_encaisse_annee_c'], 5000)

    def test_seuils_franchise_et_micro_orange_rouge(self):
        self.pret(tva_regime='franchise', tva_intra='', micro=True, activite='services', debut_activite='2025-01-10')
        d = self.c.emettre('lab3d', self.facture(ht='40000', tva='0')['id'])
        def jauges():
            return {j['id']: j for j in self.c.tableau('lab3d')['seuils']['jauges']}
        self.assertEqual(jauges()['franchise']['urgence'], 'vert')          # rien d'encaissé
        self.c.paiement('lab3d', d['id'], 31000)                              # 31 000 / 37 500 = 82,7 %
        j = jauges()
        self.assertEqual((j['franchise']['urgence'], j['micro']['urgence']), ('orange', 'vert'))
        self.c.paiement('lab3d', d['id'], 9000)                               # 40 000 > 37 500 mais < 41 250
        j = jauges()
        self.assertEqual(j['franchise']['urgence'], 'rouge')
        self.assertIn('1er janvier 2027', j['franchise']['message'])
        self.c.paiement('lab3d', self.c.emettre('lab3d', self.facture(ht='5000', tva='0')['id'])['id'], 5000)   # 45 000 > 41 250
        self.assertIn('dès le jour du dépassement', jauges()['franchise']['message'])
        self.assertEqual(jauges()['franchise']['cumul_c'], 4500000)

    def test_seuils_prorata_annee_de_creation_et_cloisonnement(self):
        self.pret(tva_regime='franchise', tva_intra='', micro=True, debut_activite='2026-09-07')
        j = {x['id']: x for x in self.c.tableau('lab3d')['seuils']['jauges']}
        self.assertEqual(j['franchise']['seuil_c'], round(3750000 * 116 / 365))   # 7/09 → 31/12 = 116 jours
        self.assertIn('prorata', j['franchise']['message'])
        self.assertEqual(j['micro']['seuil_c'], 8360000)
        self.assertEqual(self.c.tableau('arpagona')['seuils']['jauges'][0]['cumul_c'], 0)   # franchise par défaut, base séparée
        self.assertEqual([x['id'] for x in self.c.tableau('arpagona')['seuils']['jauges']], ['franchise'])

    def test_couleurs_relances(self):
        self.pret()
        f = self.c.emettre('lab3d', self.facture()['id'])             # échéance 02/01/2027
        u = lambda j: (DEMAIN.__setitem__(0, date(2027, 1, 2) + timedelta(days=j)), self.c.document('lab3d', f['id'])['urgence'])[1]
        self.assertEqual(u(-30), 'vert'); self.assertEqual(u(-5), 'orange'); self.assertEqual(u(0), 'orange')
        self.assertEqual(u(1), 'orange'); self.assertEqual(u(14), 'orange'); self.assertEqual(u(15), 'rouge')
        t = self.c.tableau('lab3d')
        self.assertEqual((t['urgence'], t['impayes_n']), ('rouge', 1))
        self.assertIn('Relancer fermement', t['relances'][0]['action'])
        txt = self.c.relance_texte('lab3d', f['id'])
        self.assertIn('40 €', txt['corps']); self.assertFalse(txt['envoye'])

    # --- cloisonnement et démo
    def test_entites_cloisonnees(self):
        self.pret('lab3d'); self.pret('arpagona', siren='987654328', tva_intra='FR22987654328')
        self.facture('lab3d'); 
        e = self.c.emettre('lab3d', self.c.liste('lab3d')[0][0]['id'])
        self.assertEqual(self.c.liste('arpagona'), ([], []))
        a = self.c.emettre('arpagona', self.facture('arpagona')['id'])
        self.assertEqual((e['number'], a['number']), ('FA-L3D-2026-0001', 'FA-ARP-2026-0001'))
        with self.assertRaises(ComptaError):
            self.c.document('arpagona', e['id'] if e['id'] != a['id'] else 999)
        with self.assertRaises(ComptaError):
            self.c.etat('inconnue')
        self.assertTrue((Path(self.tmp.name) / 'compta/lab3d/compta.db').exists() and (Path(self.tmp.name) / 'compta/arpagona/compta.db').exists())

    def test_demo_separee_marquee_et_retirable(self):
        self.pret()
        reel = self.c.emettre('lab3d', self.facture()['id'])
        etat = self.c.demo_charger('lab3d')
        self.assertTrue(all(d['demo'] for d in etat['docs']) and etat['docs'])
        self.assertTrue(all(d['number'] is None or d['number'].startswith('DEMO-') for d in etat['docs']))
        self.assertEqual(reel['number'], 'FA-L3D-2026-0001')           # la démo ne consomme pas la série réelle
        self.assertEqual(self.c.tableau('lab3d')['impayes_n'], 1)       # indicateurs réels sans la démo
        self.assertEqual(etat['tableau']['urgence'], 'rouge')
        with self.assertRaises(ComptaError):
            self.c.demo_charger('lab3d')
        txt = pdf_texte(self.c.pdf('lab3d', etat['docs'][2]['id']))
        self.assertIn('DEMO', txt)
        self.c.demo_retirer('lab3d')
        self.assertFalse(self.c.etat('lab3d')['a_demo'])
        self.assertEqual(self.c.document('lab3d', reel['id'])['number'], 'FA-L3D-2026-0001')   # le réel reste
        self.assertTrue(self.c.controle('lab3d')['ok'])

    # --- agent
    def test_l_agent_prepare_mais_ne_valide_rien(self):
        self.pret()
        cl = self.c.save_client('lab3d', {'name': 'Client agent', 'kind': 'pro', 'address': 'a', 'cp': '1', 'ville': 'v'}, actor='agent')
        q = self.c.save_doc('lab3d', {'type': 'devis', 'client_id': cl['id'], 'delay_text': 'x', 'lines': [{'desc': 'x', 'qty': '1', 'pu_ht': '10', 'tva': '20'}]}, actor='agent')
        f = self.c.save_doc('lab3d', {'type': 'facture', 'client_id': cl['id'], 'lines': [{'desc': 'x', 'qty': '1', 'pu_ht': '10', 'tva': '20'}]}, actor='agent')
        for fn in (lambda: self.c.devis_statut('lab3d', q['id'], 'envoye', 'agent'), lambda: self.c.emettre('lab3d', f['id'], 'agent'),
                   lambda: self.c.set_profil('lab3d', {'nom': 'X'}, 'agent'), lambda: self.c.confirmer_profil('lab3d', 'agent'),
                   lambda: self.c.envoye('lab3d', f['id'], 'agent')):
            with self.assertRaises(ComptaError) as e:
                fn()
            self.assertEqual(e.exception.status, 403)
        self.assertIsNone(self.c.document('lab3d', f['id'])['number'])

    def test_versionnement_git_et_sauvegarde(self):
        c = Compta(Path(self.tmp.name) / 'g', today=lambda: DEMAIN[0], git=True)
        c.set_profil('lab3d', PROFIL_OK); c.confirmer_profil('lab3d')
        cl = c.save_client('lab3d', {'name': 'C', 'kind': 'pro', 'address': 'a', 'siren': '123456789'})
        c.emettre('lab3d', c.save_doc('lab3d', {'type': 'facture', 'client_id': cl['id'], 'lines': [{'desc': 'x', 'qty': '1', 'pu_ht': '10', 'tva': '20'}]})['id'])
        import subprocess
        log = subprocess.run(['git', 'log', '--oneline'], cwd=str(Path(self.tmp.name) / 'g'), capture_output=True, text=True).stdout
        self.assertIn('facture FA-L3D-2026-0001 émise', log)
        self.assertTrue((Path(self.tmp.name) / 'g/lab3d/pieces/FA-L3D-2026-0001.pdf').exists())
        res = c.sauvegarder(Path(self.tmp.name) / 'bk')
        self.assertTrue(all(r['integrity'] == 'ok' for r in res))

    # --- logo de l'émetteur
    def _doc_simple(self, e):
        self.pret(e)
        cl = self.client(e)
        return self.c.save_doc(e, {'type': 'devis', 'client_id': cl['id'], 'lines': [{'desc': 'Prestation', 'qty': '5', 'pu_ht': '80', 'tva': '0'}]})

    def test_logo_lab3d_dans_le_pdf_et_pas_arpagona(self):
        a = self.c.pdf('lab3d', self._doc_simple('lab3d')['id'])
        b = self.c.pdf('arpagona', self._doc_simple('arpagona')['id'])
        self.assertIn(b'/Subtype /Image', a)
        self.assertIn(b'/SMask', a)
        self.assertIn(b'/XObject', a)
        self.assertNotIn(b'/Subtype /Image', b)             # ARPAGONA : rendu inchangé, sans logo
        self.assertEqual(self.c.profil('lab3d')['logo'], 'logo-lab3d.png')
        self.assertEqual(self.c.profil('arpagona')['logo'], '')

    def test_logo_lab3d_sur_facture_demo_et_emise(self):
        self.pret('lab3d')
        self.c.demo_charger('lab3d')
        demo = [d for d in self.c.liste('lab3d', demo=True)[0] if d['type'] == 'facture'][0]
        self.assertIn(b'/Subtype /Image', self.c.pdf('lab3d', demo['id']))
        f = self.facture()
        self.c.emettre('lab3d', f['id'])
        self.assertIn(b'/Subtype /Image', self.c.pdf('lab3d', f['id']))

    def test_logo_absent_ou_chemin_piege_ne_casse_pas_le_pdf(self):
        from arpagona_api import compta_pdf
        self.assertIsNone(compta_pdf.charger_logo({'logo': 'inexistant.png'}))
        self.assertIsNone(compta_pdf.charger_logo({'logo': '../../etc/passwd'}))
        self.assertIsNone(compta_pdf.charger_logo({'logo': 'logo-lab3d.txt'}))
        self.assertIsNone(compta_pdf.charger_logo({}))
        w, h, rgb, alpha = compta_pdf.charger_logo({'logo': 'logo-lab3d.png'})
        self.assertEqual((len(rgb), len(alpha)), (w * h * 3, w * h))
        self.assertEqual(set(rgb[:3]), {0x12, 0x0F, 0x22})


if __name__ == '__main__':
    unittest.main()
