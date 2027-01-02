#!/usr/bin/python3
"""GONA dans le navigateur partagé. Passe par Mission Control, qui applique la règle de la main.

  navigateur_cli.py ouvrir https://exemple.fr     navigateur_cli.py lire
  navigateur_cli.py remplir 4 "texte"             navigateur_cli.py cliquer 7
  navigateur_cli.py choisir 5 "France"            navigateur_cli.py touche Enter
  navigateur_cli.py defiler 600                   navigateur_cli.py nav precedent|suivant|recharger|stop
  navigateur_cli.py onglet nouveau | activer ID | fermer ID
  navigateur_cli.py dialogue ok|annuler [texte]   navigateur_cli.py capture /chemin/image.jpg
  navigateur_cli.py message "Tape ton mot de passe puis rends la main"
  navigateur_cli.py attendre 600                  navigateur_cli.py etat

Les numéros viennent du dernier « lire ». Codes de sortie : 0 fait, 3 Thibaud a la main, 4 relire la page, 1 autre refus."""
import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.request

import config

URL = os.environ.get('GONA_MC_URL', 'https://127.0.0.1:8710')


def appeler(corps, delai=100):
    ctx = None
    if URL.startswith('https:'):
        ctx = ssl.create_default_context(cafile=os.environ.get('GONA_MC_TLS_CERT', str(config.PROFILE / 'gona-mission-control/tls/server.crt')))
        ctx.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    r = urllib.request.Request(URL + '/api/navigateur/agent', json.dumps(corps).encode(), {
        'Content-Type': 'application/json', 'X-Gona': '1', 'X-MC-Token': config.TOKEN_FILE.read_text().strip()})
    try:
        with urllib.request.urlopen(r, timeout=delai, context=ctx) as f:
            return 200, json.load(f)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except ValueError:
            return e.code, {'error': 'Réponse illisible'}


def corps(a):
    op, x = a[0], a[1:]
    if op in ('etat', 'lire', 'capture'):
        return {'op': op}
    if op == 'ouvrir':
        return {'op': op, 'url': x[0]}
    if op in ('remplir', 'choisir'):
        return {'op': op, 'ref': int(x[0]), 'texte': sys.stdin.read() if x[1] == '-' else x[1]}
    if op == 'cliquer':
        return {'op': op, 'ref': int(x[0])}
    if op == 'touche':
        return {'op': op, 'touche': x[0]}
    if op == 'defiler':
        return {'op': op, 'dy': float(x[0]) if x else 600}
    if op == 'nav':
        return {'op': op, 'sens': x[0]}
    if op == 'onglet':
        return {'op': op, 'sous': x[0], 'id': x[1] if len(x) > 1 else None}
    if op == 'dialogue':
        return {'op': op, 'ok': x[0] == 'ok', 'texte': x[1] if len(x) > 1 else ''}
    if op == 'message':
        return {'op': op, 'texte': x[0]}
    raise IndexError


def main(a):
    if a and a[0] == 'attendre':
        fin, ep = time.monotonic() + (float(a[1]) if len(a) > 1 else 600), None
        while time.monotonic() < fin:
            st, d = appeler({'op': 'attendre', 's': min(50, max(1, int(fin - time.monotonic()))), 'epoque': ep})
            if st != 200:
                break
            if d['rendue']:
                print('Thibaud a rendu la main : relis la page.')
                return 0
            ep = d['epoque']
        else:
            print('Main non rendue.')
            return 3
    else:
        try:
            demande = corps(a)
        except (IndexError, ValueError):
            print(__doc__)
            return 2
        st, d = appeler(demande)
        if st == 200:
            if 'jpeg' in d:
                import base64
                if len(a) < 2:
                    print('Chemin de capture requis'); return 2
                fd = os.open(a[1], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, 'wb') as f:
                    f.write(base64.b64decode(d['jpeg']))
                d = {'ok': True, 'fichier': a[1]}
            print(json.dumps(d, ensure_ascii=False, indent=1))
            return 0
    print(d.get('error', 'Refus'), file=sys.stderr)
    return {'main_thibaud': 3, 'relire': 4}.get(d.get('code'), 1)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
