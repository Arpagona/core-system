"""Présence éphémère de Codex CLI Astra, sans journal ni écriture."""
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import atelier_projection as ap

MODELE = 'gpt-6.3-astra'
POSITION = (11.6, 10.15)


def _astra(argv):
    programme = os.path.basename(argv[0])
    if programme in ('node', 'nodejs') and len(argv) > 1 and os.path.basename(argv[1]) == 'codex.js':
        argv = argv[1:]
    elif programme != 'codex':
        return False

    commande = modele = None
    args = iter(argv[1:])
    for arg in args:
        option, egal, valeur = arg.partition('=')
        if option in ('--help', '-h', '--version', '-V', 'login', 'app-server'):
            return False
        if option in ('-m', '--model', '-c', '--config'):
            if not egal:
                valeur = next(args, '')
            if option in ('-m', '--model'):
                modele = valeur
            else:
                cle, _, contenu = valeur.partition('=')
                if cle.strip() == 'model':
                    modele = contenu.strip().strip('"')
        elif option in ('-C', '--cd', '-s', '--sandbox', '-p', '--profile', '-i', '--image',
                        '--effort', '--web-search', '--add-dir', '--output-schema', '-o',
                        '--output-last-message', '--color', '--enable', '--disable'):
            if not egal:
                next(args, None)
        elif arg == '--':
            break
        elif not arg.startswith('-') and commande is None:
            if arg not in ('exec', 'resume'):
                return False
            commande = arg
    return commande is not None and modele == MODELE


def _stat(dossier):
    if dossier.stat().st_uid != os.getuid():
        raise PermissionError
    # Le nom entre parenthèses peut lui-même contenir des espaces et des ')'.
    etat, parent, groupe, *_ = (dossier / 'stat').read_bytes().rsplit(b')', 1)[1].split()
    if etat in (b'Z', b'X', b'x'):
        raise ProcessLookupError
    return int(parent), int(groupe)


def _carte(dossier, parent):
    for niveau in range(6):
        try:
            if niveau:
                parent, _ = _stat(dossier)
            for entree in (dossier / 'environ').read_bytes().split(b'\0'):
                if entree.startswith(b'HERMES_KANBAN_TASK='):
                    valeur = entree.partition(b'=')[2]
                    if re.fullmatch(rb't_[a-zA-Z0-9_-]+', valeur):
                        return valeur.decode('ascii')
                    return None
        except (OSError, ValueError, IndexError):
            break
        if parent <= 0:
            break
        dossier = dossier.parent / str(parent)
    return None


def processus_astra_cli(proc_root='/proc'):
    """Un groupe vivant par lancement, associé uniquement à son éventuel ID de carte."""
    groupes = {}
    try:
        dossiers = list(Path(proc_root).iterdir())
    except OSError:
        return groupes
    for dossier in dossiers:
        if not dossier.name.isdecimal():
            continue
        try:
            parent, groupe = _stat(dossier)
            argv = (dossier / 'cmdline').read_bytes().rstrip(b'\0').decode(errors='replace').split('\0')
            if _astra(argv):
                carte = _carte(dossier, parent)
                if _stat(dossier) == (parent, groupe):
                    groupes[groupe] = groupes.get(groupe) or carte
        except (OSError, ValueError, IndexError):
            continue
    return groupes


def agent_astra_cli(board, taches=(), cfg=None, proc_root='/proc'):
    groupes = processus_astra_cli(proc_root)
    if not groupes:
        return None
    carte = next((groupes[g] for g in sorted(groupes) if groupes[g]), None)
    mission = tache = None
    if carte:
        cle = board + '/' + carte
        visible = next((t for t in taches if t['key'] == cle), None)
        titre = None
        if visible:
            tache, titre = cle, visible['titre']
        elif cfg:
            try:
                with closing(ap._ro(cfg.board_path(board))) as con:
                    ligne = con.execute('SELECT title FROM tasks WHERE id = ?', (carte,)).fetchone()
                    if ligne:
                        titre = ap.expurger(ligne[0], 200) if ligne[0] else None
            except (OSError, sqlite3.Error, ValueError, ap.AtelierError):
                pass
        mission = {'board': board, 'carte': carte, 'titre': titre}
    return {
        'id': 'astra-cli', 'nom': 'astra cli', 'role': 'worker Codex CLI',
        'modele': 'Astra', 'modele_id': MODELE, 'fournisseur': 'openai-codex',
        'profil': 'cli', 'consigne': None, 'etat': 'travail',
        'etat_label': 'exécution réelle Codex CLI Astra (processus vivant)',
        'zone': 'production', 'pos': list(POSITION), 'cible': list(POSITION),
        'tache': tache, 'mission': mission, 'run': None,
        'dernier_signal': datetime.now(timezone.utc).isoformat(),
    }
