#!/usr/bin/python3
"""Outil de l'agent : onglet Compta de Mission Control GONA (devis, factures LAB3D / ARPAGONA).

  mc_compta.py etat [lab3d|arpagona]          tableau de bord : encaissé, impayés, relances (sans entité : résumé des deux)
  mc_compta.py client ENTITE  < client.json   crée ou met à jour un client (brouillon de fiche)
  mc_compta.py doc ENTITE     < doc.json      crée ou modifie un BROUILLON de devis ou de facture
  mc_compta.py relance ENTITE ID              texte de relance préparé (non envoyé)
  mc_compta.py pdf ENTITE ID --out F.pdf      enregistre le PDF d'une pièce

Devis à la voix (l'agent structure la phrase, l'outil fait le travail ; chaque réponse a un champ "statut") :
  mc_compta.py chercher ENTITE "nom"          clients qui correspondent (vide = absent, plusieurs = homonymes)
  mc_compta.py devis-vocal ENTITE --client "nom" --montant 300 --prestation "…" [--quantite N] [--delai "…"]
        [--validite-jours N] [--client-id ID] [--nouveau-client "Nom complet" --type pro|particulier] [--ttc] [--phrase "…"] [--demo]
        → statut "question" (client absent/homonyme/approchant, montant ou prestation manquant : POSE la question) ou "brouillon_pret"
  mc_compta.py devis-corriger ENTITE ID [--montant X] [--ligne N] [--prestation "…"] [--quantite N] [--remise-pct P]
        [--ajouter "désignation:quantité:prix"] [--supprimer-ligne N] [--client "…"|--client-id ID] [--delai "…"]
        [--validite-jours N] [--note "…"]            → "corrige" + liste des modifications (à relire à voix haute)
  mc_compta.py devis-voir ENTITE ID           état actuel du devis (lignes, total, manques)
  mc_compta.py devis-annuler ENTITE ID        supprime un brouillon non numéroté
Devis chiffré, prix choisi dans « À toi » (fourchette sur tarifs vérifiés ; rien n'est créé avant le choix de Thibaud) :
  mc_compta.py devis-prix ENTITE --client "nom" --prestation "…" --spec spec.json [--mail mail.json] [--email E --type particulier|pro]
        [--card t_xxxxxxxx --board gona] [--demo]     → lot « À toi » (prix recommandé, alternatives, montant libre) ; idempotent
        Au choix : devis brouillon (devis-vocal / devis-corriger), PDF d'aperçu BROUILLON, brouillon de mail avec PDF dans la boîte de l'entité.
  mc_compta.py devis-prix-etat LOT | devis-prix-actualiser LOT (après validation humaine : PDF + brouillon à jour, même prix)
La VALIDATION d'un devis préparé est refusée à l'agent (403) : seul Thibaud la donne, dans l'onglet Compta.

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


def _devis_prix(a):
    import devis_prix as dp
    try:
        if a.cmd == 'devis-prix':
            if not (a.client and a.prestation):
                return {'ok': False, 'error': '--client et --prestation obligatoires'}
            env = {k: os.environ[k] for k in ('GONA_MC_PORT', 'GONA_MC_TOKEN_FILE', 'GONA_MC_PROFILE', 'GONA_QCM_DIR', 'GONA_QCM_DECISIONS', 'GONA_MAIL_HUB', 'GONA_PROFILE')
                   if os.environ.get(k)}
            env['GONA_MC_PORT'] = PORT
            env['GONA_MC_TOKEN_FILE'] = str(TOKEN_FILE)
            client = {'nom': a.client}
            if a.email:
                client['email'] = a.email
            if a.type:
                client['kind'] = a.type
            mail = json.loads(Path(a.mail).read_text(encoding='utf-8')) if a.mail else None
            return dp.proposer(a.entity, client, a.prestation, json.loads(Path(a.spec).read_text(encoding='utf-8')), mail, a.card, a.board,
                               demo=a.demo, titre=a.titre, api=call, hook_env=env)
        if a.cmd == 'devis-prix-hook':
            return dp.appliquer(a.lot, api=call)
        if a.cmd == 'devis-prix-suite-hook':
            return dp.suite(a.lot)
        if a.cmd == 'devis-prix-actualiser':
            return dp.actualiser(a.lot, api=call)
        return dict(dp.etat_lot(a.lot), ok=True)
    except dp.DevisPrixError as e:
        return {'ok': False, 'error': str(e)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('etat'); s.add_argument('entity', nargs='?')
    for n in ('client', 'doc'):
        s = sub.add_parser(n); s.add_argument('entity')
    s = sub.add_parser('chercher'); s.add_argument('entity'); s.add_argument('q'); s.add_argument('--demo', action='store_true')
    s = sub.add_parser('devis-vocal'); s.add_argument('entity')
    for o in ('--client', '--prestation', '--delai', '--phrase', '--nouveau-client', '--type'):
        s.add_argument(o)
    s.add_argument('--montant'); s.add_argument('--quantite'); s.add_argument('--validite-jours', type=int); s.add_argument('--client-id', type=int)
    s.add_argument('--ttc', action='store_true'); s.add_argument('--demo', action='store_true')
    s = sub.add_parser('devis-corriger'); s.add_argument('entity'); s.add_argument('id', type=int)
    for o in ('--montant', '--prestation', '--quantite', '--remise-pct', '--ajouter', '--delai', '--note', '--client', '--type', '--nouveau-client'):
        s.add_argument(o)
    s.add_argument('--ligne', type=int); s.add_argument('--supprimer-ligne', type=int); s.add_argument('--validite-jours', type=int); s.add_argument('--client-id', type=int)
    for n in ('devis-voir', 'devis-annuler'):
        s = sub.add_parser(n); s.add_argument('entity'); s.add_argument('id', type=int)
    s = sub.add_parser('devis-prix'); s.add_argument('entity')
    for o in ('--client', '--prestation', '--email', '--type', '--card', '--titre'):
        s.add_argument(o)
    s.add_argument('--spec', required=True); s.add_argument('--mail'); s.add_argument('--board', default='gona'); s.add_argument('--demo', action='store_true')
    for n in ('devis-prix-hook', 'devis-prix-suite-hook', 'devis-prix-actualiser', 'devis-prix-etat'):
        s = sub.add_parser(n); s.add_argument('lot')
    s = sub.add_parser('relance'); s.add_argument('entity'); s.add_argument('id', type=int)
    s = sub.add_parser('pdf'); s.add_argument('entity'); s.add_argument('id', type=int); s.add_argument('--out', required=True)
    a = ap.parse_args(argv)
    if a.cmd == 'etat':
        r = call('/api/compta' + ('/' + a.entity if a.entity else ''))
        if a.entity and 'tableau' in r:   # sortie courte : le détail des pièces reste dans l'onglet
            r = {'nom': r['nom'], 'pret': r['pret'], 'manquants': r['manquants'], 'tableau': r['tableau']}
    elif a.cmd in ('client', 'doc'):
        r = call('/api/compta/%s/%s' % (a.entity, a.cmd), json.loads(sys.stdin.read()))
    elif a.cmd == 'chercher':
        r = call('/api/compta/%s/client_chercher' % a.entity, {'q': a.q, 'demo': a.demo})
    elif a.cmd == 'devis-vocal':
        b = {'client': a.client, 'prestation': a.prestation, 'montant': a.montant, 'quantite': a.quantite, 'delai': a.delai,
             'validite_jours': a.validite_jours, 'client_id': a.client_id, 'ttc': a.ttc, 'phrase': a.phrase, 'demo': a.demo}
        if a.nouveau_client:
            b['nouveau_client'] = {'name': a.nouveau_client, 'kind': a.type or 'particulier'}
        r = call('/api/compta/%s/devis_vocal' % a.entity, {k: v for k, v in b.items() if v not in (None, '', False) or k == 'demo'})
    elif a.cmd == 'devis-corriger':
        b = {'id': a.id, 'montant': a.montant, 'prestation': a.prestation, 'quantite': a.quantite, 'remise_pct': a.remise_pct, 'delai': a.delai,
             'notes': a.note, 'client': a.client, 'client_id': a.client_id, 'ligne': a.ligne, 'supprimer_ligne': a.supprimer_ligne,
             'validite_jours': a.validite_jours}
        if a.ajouter:
            parts = a.ajouter.rsplit(':', 2)
            b['ajouter'] = {'desc': parts[0], 'qty': parts[1] if len(parts) == 3 else '1', 'pu_ht': parts[-1]} if len(parts) >= 2 else {'desc': a.ajouter}
        if a.nouveau_client:
            b['nouveau_client'] = {'name': a.nouveau_client, 'kind': a.type or 'particulier'}
        r = call('/api/compta/%s/devis_corriger' % a.entity, {k: v for k, v in b.items() if v is not None})
    elif a.cmd.startswith('devis-prix'):
        r = _devis_prix(a)
    elif a.cmd == 'devis-voir':
        r = call('/api/compta/%s/doc/%d' % (a.entity, a.id))
    elif a.cmd == 'devis-annuler':
        r = call('/api/compta/%s/doc_supprimer' % a.entity, {'id': a.id})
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
