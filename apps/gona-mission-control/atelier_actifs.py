"""Agents réellement actifs de L'Atelier — télémétrie réelle, lecture seule.

Un agent affiché = **une exécution active distincte**, jamais une carte assignée
sans signal vérifié. Deux sources réelles, aucune invention :

- **worker Hermes** : tentative `task_runs.status = 'running'` sans fin, pid du
  worker vivant, dernier signal frais (≤ seuil, 180 s par défaut). Le dernier
  signal est l'appel au modèle observé dans `session_model_usage` (session
  `owner_admitted` du run, `task` vide, `api_call_count > 0`) ou, à défaut, le
  battement du worker (`last_heartbeat_at`).
- **Codex CLI** : groupe de processus vivant détecté par `/proc`
  (`atelier_cli.processus_astra_cli`) ; un agent par groupe, jamais un doublon.

Le modèle affiché n'est **observé** que s'il vient d'une source observée
(`session_model_usage.model`, ou ligne de commande du processus Codex CLI). Le
modèle demandé par la carte (`model_override` / défaut de politique) est rendu
à part : il ne prouve pas l'exécution et n'est jamais présenté comme observé.

Aucun identifiant de session, aucun chemin de base ni texte libre n'est exposé.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import atelier_cli
import atelier_modeles as modeles
import atelier_projection as ap

MAX_ACTIFS = 8
SEUIL_DEFAUT = ap.SEUIL_ACTIVITE_S
GENRE_MODELE = 'appel_modele'
GENRE_BATTEMENT = 'battement'
GENRE_PROCESSUS = 'processus'
NON_OBSERVE = 'Modèle non observé'


def seuil():
    """Fenêtre de fraîcheur d'un signal, bornée (même règle que l'Atelier)."""
    try:
        seconds = int(os.environ.get('ATELIER_SIGNAL_S', ap.SEUIL_ACTIVITE_S))
        if 1 <= seconds <= 3600:
            return seconds
    except ValueError:
        pass
    return ap.SEUIL_ACTIVITE_S


def _profil_state_db(chemin):
    """Base d'état Hermes lisible : sous <home>/.hermes/profiles/, fichier state.db."""
    if not isinstance(chemin, str) or not chemin.startswith('/'):
        return None
    try:
        cible = Path(chemin).resolve(strict=True)
    except OSError:
        return None
    if cible.name != 'state.db' or not cible.is_file():
        return None
    racine = (Path.home() / '.hermes' / 'profiles')
    try:
        cible.relative_to(racine.resolve())
    except (ValueError, OSError):
        return None
    return cible


def _sessions(con, run_ids):
    """run_id -> (base state.db, session_id) lus dans owner_admitted, rien d'autre."""
    out = {}
    if not run_ids:
        return out
    marks = ','.join('?' for _ in run_ids)
    try:
        for e in con.execute('select run_id,payload from task_events where kind=? and run_id in (%s) '
                             'order by id' % marks, ('owner_admitted', *run_ids)):
            try:
                p = json.loads(e['payload'] or '{}')
            except (ValueError, TypeError):
                continue
            if isinstance(p, dict) and isinstance(p.get('session_id'), str) and p['session_id']:
                out[e['run_id']] = (p.get('db'), p['session_id'])
    except sqlite3.Error:
        return {}
    return out


def _modele_observe(chemin, session_id):
    """(modele_id, last_seen) de l'appel modèle le plus récent de cette session, ou None."""
    cible = _profil_state_db(chemin)
    if not cible or not isinstance(session_id, str) or not session_id:
        return None
    try:
        with closing(sqlite3.connect(cible.as_uri() + '?mode=ro', uri=True, timeout=2)) as con:
            con.row_factory = sqlite3.Row
            con.execute('pragma query_only=ON')
            ligne = con.execute(
                "select model, max(last_seen) as dernier from session_model_usage "
                "where session_id = ? and coalesce(task, '') = '' and api_call_count > 0 "
                "and model is not null and model <> '' group by model "
                "order by dernier desc limit 1", (session_id,)).fetchone()
    except (sqlite3.Error, OSError, ValueError):
        return None
    if not ligne or not ligne['model']:
        return None
    return str(ligne['model']), float(ligne['dernier'] or 0)


def _titre(cfg, board, carte):
    if not cfg:
        return None
    try:
        with closing(ap._ro(cfg.board_path(board))) as con:
            ligne = con.execute('SELECT title FROM tasks WHERE id = ?', (carte,)).fetchone()
    except (OSError, sqlite3.Error, ValueError, ap.AtelierError):
        return None
    return ap.expurger(ligne[0], 200) if ligne and ligne[0] else None


def racine_proc():
    """Racine /proc pour repérer les Codex CLI vivants (surcharge de banc seulement)."""
    return os.environ.get('ATELIER_PROC_ROOT') or '/proc'


def candidats(cfg, board='gona', now=None, proc_root='/proc'):
    """Exécutions candidates (vivantes ou non) : runs en cours + groupes Codex CLI."""
    now = time.time() if now is None else now
    runs = []
    try:
        with closing(ap._ro(cfg.board_path(board))) as con:
            lignes = con.execute(
                'select r.id as run, r.task_id as carte, r.status as statut, r.worker_pid as pid, '
                'r.started_at as debut, r.last_heartbeat_at as battement, '
                't.title as titre, t.status as statut_carte, t.model_override as modele_carte, '
                't.provider_override as fournisseur_carte '
                "from task_runs r join tasks t on t.id = r.task_id "
                "where r.status = 'running' and r.ended_at is null "
                'order by r.started_at, r.id').fetchall()
            sessions = _sessions(con, [l['run'] for l in lignes])
    except (OSError, sqlite3.Error, ValueError, ap.AtelierError):
        return None
    for l in lignes:
        runs.append(dict(l, sessions=sessions.get(l['run'])))
    groupes = {}
    try:
        groupes = atelier_cli.processus_astra_cli(proc_root)
    except Exception:  # /proc illisible : le Kanban reste lisible
        groupes = {}
    return now, runs, groupes


def actifs(cfg, board='gona', now=None, proc_root='/proc', limite=MAX_ACTIFS):
    """Agents réellement actifs, un par exécution distincte, triés du plus récent.

    Retourne None si la base du board est illisible (l'appelant rend 503), sinon
    {'agents': [...], 'total': n, 'tronque': n - affichés, 'seuil': s, 'temps': iso}.
    """
    lu = candidats(cfg, board, now, proc_root)
    if lu is None:
        return None
    now, runs, groupes = lu
    ttl = seuil()
    agents = []
    for r in runs:
        battement = r.get('battement') or r.get('debut')
        observe = _modele_observe(*r['sessions']) if r.get('sessions') else None
        dernier = None
        genre = None
        if observe and observe[1] > 0 and (not battement or observe[1] >= float(battement)):
            dernier, genre = observe[1], GENRE_MODELE
        elif battement:
            dernier, genre = float(battement), GENRE_BATTEMENT
        vivant = bool(r.get('pid')) and ap._pid_vivant(r.get('pid'))
        if not (vivant and dernier and 0 <= now - dernier <= ttl):
            continue  # carte assignée sans signal vérifié : pas un agent actif
        modele_id, source = (observe[0], 'session') if observe else (None, None)
        effectif, _, _ = modeles.effectif(r.get('modele_carte'), r.get('fournisseur_carte'))
        carte = r.get('carte') if isinstance(r.get('carte'), str) else None
        agents.append({
            'id': 'run:%d' % r['run'], 'source': 'worker', 'run': r['run'],
            'nom': modeles.libelle(modele_id) if modele_id else NON_OBSERVE,
            'modele_observe': bool(modele_id), 'modele_source': source,
            'modele_id': modele_id,
            'modele_demande': modeles.libelle(effectif),
            'mission': ({'ref': '%s/%s' % (board, carte), 'carte': carte,
                         'titre': ap.expurger(r.get('titre') or '', 200) or None} if carte else None),
            'activite': {'at': ap._iso(dernier), 'genre': genre, 'age_s': int(max(0, now - dernier))},
            'debut': ap._iso(r.get('debut')), 'poste': None, 'blocage': None,
        })
    for pgid, carte in sorted(groupes.items()):
        carte = carte if isinstance(carte, str) and carte else None
        agents.append({
            'id': 'cli:%d' % pgid, 'source': 'cli', 'run': None,
            'nom': modeles.libelle(atelier_cli.MODELE), 'modele_observe': True,
            'modele_source': 'ligne_de_commande', 'modele_id': atelier_cli.MODELE,
            'modele_demande': modeles.libelle(atelier_cli.MODELE),
            'mission': ({'ref': '%s/%s' % (board, carte), 'carte': carte,
                         'titre': _titre(cfg, board, carte)} if carte else None),
            'activite': {'at': ap._iso(now), 'genre': GENRE_PROCESSUS, 'age_s': 0},
            'debut': None, 'poste': None, 'blocage': None,
        })
    # Ordre stable : activité la plus récente d'abord, puis identifiant.
    agents.sort(key=lambda a: (a['activite']['at'] or '', a['id']), reverse=True)
    total = len(agents)
    return {'agents': agents[:limite], 'total': total, 'tronque': max(0, total - limite),
            'seuil': ttl, 'temps': ap._iso(now)}


def _progression(avancement):
    """% des étapes validées (faites / total déclarés), jamais le rang de l'étape en cours.

    Sans total fiable, aucune progression : le client affiche l'état ou « — », jamais 0 %.
    """
    if not isinstance(avancement, dict):
        return None
    faites, total = avancement.get('faites'), avancement.get('total')
    if not (isinstance(faites, int) and isinstance(total, int)) or total <= 0:
        return None
    if faites < 0 or faites > total:
        return None
    return {'faites': faites, 'total': total, 'pct': int(round(100 * faites / total)),
            'unite': avancement.get('unite') or 'étapes'}


def lier_postes(resultat, proj, snap=None):
    """Attribue chaque agent à son poste par **identité de mission vérifiée**, sinon rien.

    `proj` est la projection Sunset (postes + hors_scene) du même instantané. Un
    agent dont la mission n'occupe aucun poste reste affiché sans attribution.
    Le blocage vient de la mission du poste lié, jamais d'une supposition ; la
    progression vient des étapes déclarées (`avancement`), sinon elle reste vide.
    """
    hotes = {}
    for p in proj.get('postes', []):
        ref = (p.get('mission') or {}).get('ref')
        if isinstance(ref, str) and ref and ref not in hotes:
            hotes[ref] = p
    taches = {}
    for t in (snap or {}).get('taches', []) or []:
        if isinstance(t, dict) and isinstance(t.get('key'), str):
            taches[t['key']] = t
    for a in resultat['agents']:
        a['progression'] = None
        a['etat'] = None
        ref = (a.get('mission') or {}).get('ref')
        hote = hotes.get(ref) if ref else None
        avancement = None
        if hote:
            a['poste'] = hote['id']
            mission = hote.get('mission') or {}
            a['etat'] = mission.get('etat')
            avancement = mission.get('avancement')
            b = mission.get('blocage')
            a['blocage'] = ({'cause': b.get('cause') or '', 'categorie': b.get('categorie') or 'autre'}
                            if isinstance(b, dict) else None)
        elif ref and ref in taches:
            t = taches[ref]
            avancement = {'faites': t.get('faites'), 'total': t.get('total'), 'unite': t.get('unite')}
            a['etat'] = 'En cours'
        a['progression'] = _progression(avancement)
    # Ordre d'affichage : missions vérifiées rattachées à un poste d'abord, puis la plus récente.
    agents = resultat['agents']
    agents.sort(key=lambda a: a['id'])
    agents.sort(key=lambda a: a['activite']['at'] or '', reverse=True)   # tri stable
    agents.sort(key=lambda a: a.get('poste') is None)
    return resultat


def tronquer(resultat, limite=MAX_ACTIFS):
    """Borne l'affichage : les missions rattachées à un poste passent avant les autres.

    `total` reste le nombre réel d'exécutions actives ; `tronque` dit combien ne sont
    pas affichées (jamais masquées en silence).
    """
    agents = resultat.get('agents') or []
    resultat['total'] = len(agents)
    resultat['agents'] = agents[:limite]
    resultat['tronque'] = max(0, len(agents) - limite)
    return resultat
