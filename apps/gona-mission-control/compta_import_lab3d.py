#!/usr/bin/python3
"""Prépare l'onglet Compta de LAB3D depuis les fichiers locaux de ~/lab3d-venture-zero. BROUILLONS SEULEMENT.

  compta_import_lab3d.py           import (idempotent)
  compta_import_lab3d.py --dry     montre ce qui serait créé

- Profil d'émetteur LAB3D <- devis/emetteur.json (EI micro-entrepreneur, franchise en base art. 293 B). NON confirmé :
  Thibaud confirme dans l'onglet (« Confirmer ce profil »).
- Brouillons SCAN-CARTERS (120 € HT = TTC, client à compléter) et DEV-ETR (890 € HT = TTC) depuis templates/devis-scan-carters-120ttc/*.json.
- Aucune émission, aucun envoi, aucun numéro. Relancer ne crée pas de doublon (repère « [IMPORT ...] » dans les notes).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compta

ROOT = Path.home() / 'lab3d-venture-zero'
TPL = ROOT / 'templates/devis-scan-carters-120ttc'
ENTITY = 'lab3d'


def profil_depuis_emetteur():
    e = json.loads((ROOT / 'devis/emetteur.json').read_text())
    return {'forme': 'ei', 'nom': e['nom_entrepreneur'], 'nom_commercial': e.get('nom_commercial', ''), 'siren': e['siren'],
            'adresse': e['adresse'].capitalize() if e['adresse'].isupper() else e['adresse'], 'cp': e['code_postal'], 'ville': e['commune'],
            'tva_regime': 'franchise' if e.get('tva_franchise') else 'assujetti', 'tva_intra': '', 'micro': True,
            'activite': 'services', 'debut_activite': e.get('debut_activite', ''), 'code': 'L3D'}


def brouillons():
    sc = json.loads((TPL / 'carters.json').read_text())
    et = json.loads((TPL / 'etreinte.json').read_text())
    return [
        {'repere': 'SCAN-CARTERS', 'client': None,
         'doc': {'type': 'devis', 'lines': [{'desc': sc['designation'] + ' — ' + ' '.join(sc['details']), 'qty': '1', 'pu_ht': sc['unit_price'], 'kind': 'service'}],
                 'notes': '[IMPORT SCAN-CARTERS] ' + sc['object'] + '. ' + sc['scope'] + ' ' + sc['series'] +
                          ' Client à compléter (aucun nom dans la source). Prix initial 120 € TTC : sans TVA (art. 293 B), HT = TTC.'}},
        {'repere': 'DEV-ETR',
         'client': {'name': et['client'], 'kind': 'pro', 'email': et['email']},
         'doc': {'type': 'devis', 'lines': [{'desc': et['designation'] + ' — ' + ' '.join(et['details']), 'qty': '1', 'pu_ht': et['unit_price'], 'kind': 'service'}],
                 'notes': '[IMPORT DEV-ETR] ' + et['object'] + '. ' + et['scope'] + ' Contact : ' + et['contact'].replace('À l’attention de ', '') +
                          '. ' + et['series'] + ' Adresse de facturation et SIREN du client à confirmer avant émission.'}},
    ]


def main(dry=False):
    c = compta.Compta()
    out = {'profil': None, 'brouillons': []}
    p = profil_depuis_emetteur()
    if dry:
        return {'profil': p, 'brouillons': [b['repere'] for b in brouillons()]}
    if not c.profil(ENTITY).get('siren'):                 # ne jamais écraser un profil déjà saisi
        c.set_profil(ENTITY, p, actor='human')
        out['profil'] = 'prérempli, à confirmer'
    else:
        out['profil'] = 'déjà renseigné : inchangé'
    docs, clients = c.liste(ENTITY, False)
    for b in brouillons():
        if any(('[IMPORT %s]' % b['repere']) in (d.get('notes') or '') for d in docs):
            out['brouillons'].append(b['repere'] + ' : déjà présent')
            continue
        d = dict(b['doc'])
        if b['client']:
            cl = next((x for x in clients if x['name'] == b['client']['name']), None) or c.save_client(ENTITY, b['client'], actor='agent')
            d['client_id'] = cl['id']
        r = c.save_doc(ENTITY, d, actor='agent')
        out['brouillons'].append('%s : brouillon #%d, %.2f € HT=TTC, sans numéro' % (b['repere'], r['id'], r['ttc_c'] / 100))
    return out


if __name__ == '__main__':
    print(json.dumps(main('--dry' in sys.argv), ensure_ascii=False, indent=1))
