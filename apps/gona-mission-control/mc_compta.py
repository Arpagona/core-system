#!/usr/bin/python3
"""Outil de l'agent : onglet Compta de Mission Control GONA (devis, factures LAB3D / ARPAGONA).

  mc_compta.py etat [lab3d|arpagona]          tableau de bord : encaissé, impayés, relances (sans entité : résumé des deux)
  mc_compta.py client ENTITE  < client.json   crée ou met à jour un client (brouillon de fiche)
  mc_compta.py doc ENTITE     < doc.json      crée ou modifie un BROUILLON de devis ou de facture
  mc_compta.py relance ENTITE ID              texte de relance préparé (non envoyé)
  mc_compta.py pdf ENTITE ID --out F.pdf      enregistre le PDF d'une pièce

L'agent PRÉPARE seulement. Le service refuse (403) à l'agent : émettre, marquer envoyé, enregistrer un paiement,
modifier ou confirmer le profil d'émetteur, émettre un avoir. Ces actes sont à Thibaud, dans l'onglet Compta.
Sortie : une ligne JSON, code 0 si accepté. Données réelles uniquement : ne jamais inventer un client, un SIREN ou un prix.
"""
import argparse
import json
import os
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path

PROFILE = Path(os.environ.get('GONA_MC_PROFILE', str(Path.home() / '.hermes/profiles' / os.environ.get('GONA_MC_PROFILE_NAME', 'gpt5'))))
TOKEN_FILE = Path(os.environ.get('GONA_MC_TOKEN_FILE', str(PROFILE / 'gona-mission-control/token')))
PORT = os.environ.get('GONA_MC_PORT', '8710')


def call(path, body=None, raw=False):
    token = TOKEN_FILE.read_text().strip()
    crt = PROFILE / 'gona-mission-control/tls/server.crt'
    ctx = ssl.create_default_context(cafile=str(crt) if crt.is_file() else None); ctx.check_hostname = False
    last = None
    for scheme in ('https', 'http'):
        req = urllib.request.Request('%s://127.0.0.1:%s%s' % (scheme, PORT, path),
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={'X-MC-Token': token, 'X-Gona': '1', 'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=60, context=ctx if scheme == 'https' else None) as r:
                data = r.read()
                return data if raw else json.loads(data)
        except urllib.error.HTTPError as e:
            try:
                return {'ok': False, 'error': json.loads(e.read()).get('error', 'refusé')}
            except ValueError:
                return {'ok': False, 'error': 'refusé (%s)' % e.code}
        except (urllib.error.URLError, OSError) as e:
            last = e
    return {'ok': False, 'error': 'service injoignable (%s)' % last}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('etat'); s.add_argument('entity', nargs='?')
    for n in ('client', 'doc'):
        s = sub.add_parser(n); s.add_argument('entity')
    s = sub.add_parser('relance'); s.add_argument('entity'); s.add_argument('id', type=int)
    s = sub.add_parser('pdf'); s.add_argument('entity'); s.add_argument('id', type=int); s.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    if a.cmd == 'etat':
        r = call('/api/compta' + ('/' + a.entity if a.entity else ''))
        if a.entity and 'tableau' in r:   # sortie courte : le détail des pièces reste dans l'onglet
            r = {'nom': r['nom'], 'pret': r['pret'], 'manquants': r['manquants'], 'tableau': r['tableau']}
    elif a.cmd in ('client', 'doc'):
        r = call('/api/compta/%s/%s' % (a.entity, a.cmd), json.loads(sys.stdin.read()))
    elif a.cmd == 'relance':
        r = call('/api/compta/%s/relance/%d' % (a.entity, a.id))
    else:
        data = call('/api/compta/%s/pdf/%d' % (a.entity, a.id), raw=True)
        if isinstance(data, dict):
            r = data
        else:
            Path(a.out).write_bytes(data); r = {'ok': True, 'fichier': a.out, 'octets': len(data)}
    print(json.dumps(r, ensure_ascii=False))
    return 0 if not (isinstance(r, dict) and r.get('ok') is False) and 'error' not in (r if isinstance(r, dict) else {}) else 1


if __name__ == '__main__':
    sys.exit(main())
