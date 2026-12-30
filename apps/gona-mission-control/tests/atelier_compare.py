#!/usr/bin/env python3
"""Contrôle porte 3 — comparaison Kanban source (SQLite) ↔ banc L'Atelier V2 (HTTP, lecture seule).

Vérifie : clés uniques et complètes (scène + closes = source), compteurs par zone, quai Terminé sans
accumulation, pauses visibles, lots À toi sans question, isolation des tenants et des boards,
expurgation (aucun chemin absolu, aucun corps de carte), refus d'écriture, bases inchangées.

Usage : python3 tests/atelier_compare.py [--port 8791] [--board gona --board default] [--json chemin]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
import atelier_projection as ap  # noqa: E402

PARIS = ZoneInfo('Europe/Paris')
ZONES_SCENE = ['reception', 'production', 'atoi', 'reporte', 'termine']


def get(base, chemin, **params):
    url = base + chemin
    if params:
        url += '?' + '&'.join('%s=%s' % (k, urllib.parse.quote(str(v))) for k, v in params.items())
    with urllib.request.urlopen(url, timeout=20) as r:
        return r.status, json.loads(r.read())


def http_sans_ecriture(url, methode):
    req = urllib.request.Request(url, data=b'{}', method=methode)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def empreinte(path):
    p = Path(path)
    return {'sha256': hashlib.sha256(p.read_bytes()).hexdigest(), 'mtime_ns': p.stat().st_mtime_ns, 'taille': p.stat().st_size}


def parcourir_closes(base, board, gen, statut, tenant=None, responsable=None, limite=100):
    vus, apres, pages = [], None, 0
    while True:
        params = dict(board=board, generation=gen, statut=statut, limite=limite)
        if apres:
            params['apres'] = apres
        if tenant:
            params['tenant'] = tenant
        if responsable:
            params['responsable'] = responsable
        code, d = get(base, '/api/atelier/closes', **params)
        if code != 200 or not d.get('ok'):
            raise RuntimeError('closes %s : %s' % (board, d.get('erreur')))
        vus += d['cartes']
        pages += 1
        apres = d.get('suivant')
        if not apres:
            return vus, pages


def controler(base, cfg, board):
    res = {'board': board, 'controles': [], 'ecarts': []}

    def ok(nom, condition, detail):
        res['controles'].append({'controle': nom, 'ok': bool(condition), 'detail': detail})
        if not condition:
            res['ecarts'].append('%s : %s' % (nom, detail))

    # 1. Source : projection complète du board (une transaction, lecture seule).
    reg = ap.registre(cfg, board)
    gen_src = reg.rafraichir(ttl=0)
    gen_src, etat = reg.etat(gen_src)
    cartes_src = etat['cartes']
    zones_src = Counter(c['zone'] for c in cartes_src.values())
    ouvertes_src = {k for k, c in cartes_src.items() if c['raw']['status'] not in ('done', 'archived')}
    done_src = {k for k, c in cartes_src.items() if c['raw']['status'] == 'done'}
    closes_src = {k for k, c in cartes_src.items() if c['raw']['status'] in ('done', 'archived')}

    # 2. Scène (snapshot mode réel) : clés uniques, sous-ensemble de la source, toutes les ouvertes.
    code, snap = get(base, '/api/atelier/snapshot', monde='reel', board=board)
    ok('snapshot réel HTTP 200', code == 200 and snap.get('ok') and snap.get('monde') == 'reel' and not snap.get('demo'),
       'code %s, monde %s' % (code, snap.get('monde')))
    taches = snap['taches']
    cles_scene = {t['key'] for t in taches}
    ok('clés uniques dans la scène', len(cles_scene) == len(taches), '%d clés pour %d objets' % (len(cles_scene), len(taches)))
    ok('clés de la scène ⊆ source SQLite', cles_scene <= set(cartes_src),
       'inconnues : %s' % sorted(cles_scene - set(cartes_src))[:5])
    ok('toutes les cartes ouvertes sont dans la scène', ouvertes_src <= cles_scene,
       'manquantes : %s' % sorted(ouvertes_src - cles_scene)[:5])
    quai = {t['key'] for t in taches if t['zone'] == 'termine'}
    ok('quai Terminé = 3 derniers livrés au plus (pas d’accumulation)', len(quai) <= 3 and quai <= done_src,
       '%d au quai ; %d cartes done en source' % (len(quai), len(done_src)))
    comp = snap['info']['compteurs']
    recompte = {z: zones_src.get(z, 0) for z in ZONES_SCENE}
    ok('compteurs de zones = recomptage source', comp['zones'] == recompte, 'banc %s / source %s' % (comp['zones'], recompte))
    ok('compteur Terminé affiché = nombre sur le quai', comp.get('termine_affiches') == len(quai),
       '%s / %d' % (comp.get('termine_affiches'), len(quai)))
    ok('curseur = max(task_events.id)', isinstance(snap.get('curseur'), int) and snap['curseur'] >= int(snap['info']['curseurs']['max_event_id']),
       'curseur %s / max %s' % (snap.get('curseur'), snap['info']['curseurs'].get('max_event_id')))

    # 3. Closes (porte 3) : scène + closes = source, sans doublon ni perte.
    clos, pages = parcourir_closes(base, board, snap['generation'], 'tous')
    cles_closes = {c['key'] for c in clos}
    ok('closes sans doublon', len(cles_closes) == len(clos), '%d clés / %d lignes' % (len(cles_closes), len(clos)))
    ok('intersection scène/closes = quai Terminé seulement', (cles_closes & cles_scene) == quai,
       'intersection %s / quai %s' % (sorted(cles_closes & cles_scene)[:4], sorted(quai)))
    ok('scène + closes = toutes les clés source', (cles_closes | cles_scene) == set(cartes_src),
       'banc %d / source %d ; manquantes %s ; en trop %s' % (
           len(cles_closes | cles_scene), len(cartes_src),
           sorted(set(cartes_src) - (cles_closes | cles_scene))[:5],
           sorted((cles_closes | cles_scene) - set(cartes_src))[:5]))
    ok('closes = cartes done + archived', cles_closes == closes_src,
       'banc %d / source %d' % (len(cles_closes), len(closes_src)))

    # 4. Pauses et lots.
    pauses_src = {k for k, c in cartes_src.items() if c['raw']['status'] in ('blocked', 'scheduled', 'triage')}
    par_cle = {t['key']: t for t in taches}
    ok('pauses visibles dans la scène', pauses_src <= cles_scene, 'manquantes : %s' % sorted(pauses_src - cles_scene)[:5])
    ok('chaque pause porte un qualificatif', all(par_cle[k]['etat_label'] for k in pauses_src if k in par_cle), 'toutes qualifiées')
    lots = [t for t in taches if t.get('lot')]
    ok('lots À toi rattachés sans question', all('question' not in json.dumps(t['lot']) for t in lots),
       '%d carte(s) avec lot ouvert' % len(lots))

    # 5. Isolation des tenants dans la scène.
    tenants = sorted({v['scope']['tenant'] for v in cartes_src.values()} - {None})
    iso = []
    for t in tenants:
        code_t, s_t = get(base, '/api/atelier/snapshot', monde='reel', board=board, tenant=t)
        cl_t = {x['key'] for x in s_t['taches']}
        attendu = {k for k, v in cartes_src.items() if v['scope']['tenant'] == t}
        creer = {x['key'] for x in s_t['taches'] if x['key'] not in cartes_src}
        fuite = [k for k in cl_t if k in cartes_src and cartes_src[k]['scope']['tenant'] != t]
        iso.append((t, len(cl_t), len(attendu)))
        ok('isolation tenant %s' % t, not fuite and not creer and cl_t <= attendu,
           'scène %d / source %d / fuites %d' % (len(cl_t), len(attendu), len(fuite)))
    res['tenants'] = iso

    # 6. Expurgation : ni chemin absolu ni corps de carte servi au client.
    texte = json.dumps({'taches': taches, 'closes': clos}, ensure_ascii=False)
    chemins = re.findall(r'/(?:home|media|mnt|opt|srv|var|etc)/[\w./\-]+', texte)
    ok('aucun chemin absolu servi', not chemins, '%d chemin(s) trouvé(s) : %s' % (len(chemins), chemins[:3]))
    ok('aucun corps de carte servi', '"body"' not in texte and '"question"' not in texte, 'clés body/question absentes')
    def _cles(obj, vus=None):
        vus = set() if vus is None else vus
        if isinstance(obj, dict):
            for k, v in obj.items():
                vus.add(str(k).lower())
                _cles(v, vus)
        elif isinstance(obj, list):
            for v in obj:
                _cles(v, vus)
        return vus
    noms = _cles({'taches': taches, 'closes': clos})
    ok('aucun champ token/secret/password servi', not (noms & {'token', 'secret', 'password', 'api_key', 'jeton'}), 'champs contrôlés')

    res['generation'] = snap['generation']
    res['nb_scene'] = len(taches)
    res['nb_closes'] = len(clos)
    res['zones'] = recompte
    res['bruts'] = dict(sorted(Counter(c['raw']['status'] for c in cartes_src.values()).items()))
    res['completude'] = snap['info'].get('completude')
    return res, set(cartes_src)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8791)
    parser.add_argument('--board', action='append', default=None)
    parser.add_argument('--json', default=None)
    a = parser.parse_args(argv)
    base = 'http://127.0.0.1:%d' % a.port
    cfg = ap.Config.defaut()
    boards = a.board or ['gona', 'default']
    avant = {b: empreinte(cfg.boards[b]) for b in boards if Path(cfg.boards[b]).is_file()}

    rapport = {'quand': datetime.now(PARIS).isoformat(timespec='seconds'), 'banc': base, 'boards': {}, 'ecarts': []}
    ids = {}
    for b in boards:
        r, ids_b = controler(base, cfg, b)
        rapport['boards'][b] = r
        rapport['ecarts'] += ['%s — %s' % (b, e) for e in r['ecarts']]
        ids[b] = ids_b

    if len(boards) > 1:
        communs = set.intersection(*[ids[b] for b in boards])
        rapport['controle_boards'] = {'ids_communs': sorted(communs)}
        if communs:
            rapport['ecarts'].append('identifiants communs entre boards : %s' % sorted(communs))

    codes = {m: http_sans_ecriture(base + '/api/atelier/snapshot', m) for m in ('POST', 'PUT', 'DELETE', 'PATCH')}
    rapport['ecriture_refusee'] = codes
    if any(c != 405 for c in codes.values()):
        rapport['ecarts'].append('écriture acceptée : %s' % codes)
    apres = {b: empreinte(cfg.boards[b]) for b in boards if Path(cfg.boards[b]).is_file()}
    rapport['bases_inchangees'] = {b: avant.get(b) == apres.get(b) for b in boards}
    for b, meme in rapport['bases_inchangees'].items():
        if not meme:
            rapport['ecarts'].append('base modifiée pendant le contrôle : %s' % b)
    rapport['ok'] = not rapport['ecarts']

    texte = json.dumps(rapport, ensure_ascii=False, indent=1)
    if a.json:
        Path(a.json).write_text(texte + '\n', encoding='utf-8')
    print(texte)
    return 0 if rapport['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
