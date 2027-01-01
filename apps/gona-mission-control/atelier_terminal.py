"""L'Atelier — terminal « Codex CLI en direct » : suivi des événements publics d'un run Codex CLI local.

Lecture seule, sans shell, sans écriture chez les workers, sans inférence.
Filtrage strict côté serveur par liste blanche : seuls les genres de `GENRES`
sortent, avec un libellé construit ici à partir d'une table fixe. Les messages
de l'agent et les noms de fichiers sont expurgés (secrets masqués, longueur
bornée). Les raisonnements internes, prompts, commandes complètes, journaux
bruts et données d'autres comptes ne quittent jamais ce module.

Réservé à la session humaine propriétaire (vérifiée par l'appelant, server.py).
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import stat
import threading
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import atelier_modeles as am

# Liste blanche des genres d'événements exposés.
GENRES = ('session', 'tour', 'message', 'commande', 'outil', 'fichier', 'erreur', 'fin')

DERNIER_MAX = 60          # événements renvoyés au plus par réponse
BACKLOG = 6               # événements déjà produits montrés à la première lecture
FIN_S = 300               # durée pendant laquelle un run terminé reste « fin »
RECENT_S = 12 * 3600      # recherche du dernier run
LONGUEUR_MESSAGE = 150
LONGUEUR_NOM = 40

SECRET_RE = re.compile(
    r"(?i)(sk-[A-Za-z0-9_\-]{8,}|ghp_[A-Za-z0-9]{10,}|github_pat_[A-Za-z0-9_]{10,}"
    r"|eyJ[A-Za-z0-9_\-]{16,}|xoxb-[A-Za-z0-9\-]{10,}"
    r"|Bearer\s+\S+|Basic\s+[A-Za-z0-9+/=]{8,}"
    r"|(?:token|api[_-]?key|secret|password|passwd|auth|bws_access_token|authorization)"
    r"\s*[=:]\s*(?:(?:bearer|basic|token)\s+)?\S+)"
)
CTRL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def expurger(texte, limite=120):
    """Expurge un texte libre : secrets masqués, caractères de contrôle retirés, longueur bornée."""
    if texte is None:
        return ''
    s = SECRET_RE.sub('[masqué]', str(texte))
    s = CTRL_RE.sub(' ', s)
    s = re.sub(r'\s+', ' ', s).strip()
    if len(s) > limite:
        s = s[:limite - 1].rstrip() + '…'
    return s


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


# ------------------------------------------------------------------ processus
OPTS_A_VALEUR = ('-C', '--cd', '-s', '--sandbox', '-p', '--profile', '-i', '--image',
                 '--effort', '--web-search', '--add-dir', '--output-schema', '-o',
                 '--output-last-message', '--color', '--enable', '--disable')


def _args_codex(argv):
    """(commande, modele) si argv est un vrai `codex exec|resume`, sinon None.

    Rejette --help/--version/login/app-server (jamais un run de travail).
    """
    if not argv:
        return None
    programme = os.path.basename(argv[0])
    if programme in ('node', 'nodejs') and len(argv) > 1 and os.path.basename(argv[1]) == 'codex.js':
        argv = argv[1:]
    elif programme != 'codex':
        return None
    commande = modele = None
    args = iter(argv[1:])
    for arg in args:
        option, egal, valeur = arg.partition('=')
        if option in ('--help', '-h', '--version', '-V', 'login', 'app-server', 'codex-code-mode-host'):
            return None
        if option in ('-m', '--model', '-c', '--config'):
            if not egal:
                valeur = next(args, '')
            if option in ('-m', '--model'):
                modele = valeur
            else:
                cle, _, contenu = valeur.partition('=')
                if cle.strip() == 'model':
                    modele = contenu.strip().strip('"')
        elif option in OPTS_A_VALEUR:
            if not egal:
                next(args, None)
        elif arg == '--':
            break
        elif not arg.startswith('-') and commande is None:
            if arg not in ('exec', 'resume'):
                return None
            commande = arg
    if commande is None:
        return None
    return commande, (modele or '')


def _stat(dossier):
    if dossier.stat().st_uid != os.getuid():
        raise PermissionError
    etat, parent, groupe, *_ = (dossier / 'stat').read_bytes().rsplit(b')', 1)[1].split()
    if etat in (b'Z', b'X', b'x'):
        raise ProcessLookupError
    return int(parent), int(groupe)


def _cmdline(dossier):
    return (dossier / 'cmdline').read_bytes().rstrip(b'\0').decode(errors='replace').split('\0')


def _carte(dossier, parent):
    """ID de carte Kanban porté par le processus ou un ancêtre (≤6), jamais autre chose."""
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
            return None
        if parent <= 0:
            break
        dossier = dossier.parent / str(parent)
    return None


def _carte_par_argv(dossier, parent):
    """ID de carte déduit du dossier `workspaces/t_…` d'un script ancêtre (lanceur hors kit).

    Repli seulement quand aucun processus ne porte `HERMES_KANBAN_TASK` : le lanceur vit
    alors dans le workspace de la carte (ex. `…/workspaces/t_9171814b/run_codex_….sh`).
    """
    courant, anc_parent = dossier, parent
    for _ in range(6):
        if anc_parent <= 0:
            break
        anc = courant.parent / str(anc_parent)
        if not anc.is_dir():
            break
        try:
            argv = _cmdline(anc)
        except OSError:
            break
        for a in argv:
            # Le script peut lui-même être dans un workspace de test imbriqué.
            cartes = re.findall(r'/workspaces/(t_[a-zA-Z0-9_-]+)(?=/|$)', a)
            if cartes:
                return cartes[-1]
        try:
            anc_parent, _ = _stat(anc)
        except (OSError, ValueError, IndexError):
            break
    return None


def _flux_stdout(dossier):
    """Sortie `--json` d'un run lancé hors kit : stdout vers un .jsonl possédé par l'utilisateur."""
    try:
        cible = os.readlink(str(dossier / 'fd' / '1'))
    except OSError:
        return None
    if not cible.startswith('/') or not cible.endswith('.jsonl'):
        return None
    try:
        st = os.stat(cible)
    except OSError:
        return None
    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_size > 64 * 1024 * 1024:
        return None
    return os.path.realpath(cible)


def _racine(dossier, parent):
    """Dossier du bac (racine du run) : lanceur `lancer_codex.sh` ou cwd contenant run.jsonl."""
    courant, anc_parent = dossier, parent
    for _ in range(6):
        if anc_parent <= 0:
            break
        anc = courant.parent / str(anc_parent)
        if not anc.is_dir():
            break
        try:
            argv = _cmdline(anc)
        except OSError:
            argv = []
        try:
            cwd = os.readlink(str(anc / 'cwd'))
        except OSError:
            cwd = ''
        if cwd and any(os.path.basename(a) == 'lancer_codex.sh' for a in argv):
            for a in argv[1:]:
                if not a or a.startswith('-'):
                    continue
                candidat = a if os.path.isabs(a) else os.path.join(cwd, a)
                try:
                    if os.path.isdir(candidat):
                        return os.path.realpath(candidat)
                except OSError:
                    continue
        if cwd:
            try:
                if os.path.isfile(os.path.join(cwd, 'run.jsonl')):
                    return os.path.realpath(cwd)
            except OSError:
                pass
        try:
            anc_parent, _ = _stat(anc)
        except (OSError, ValueError, IndexError):
            break
    return None


def decouvrir(proc_root='/proc'):
    """Runs `codex exec|resume` vivants (lecture /proc seule), triés par PID."""
    trouves = []
    try:
        dossiers = list(Path(proc_root).iterdir())
    except OSError:
        return trouves
    for dossier in dossiers:
        if not dossier.name.isdecimal():
            continue
        try:
            parent, groupe = _stat(dossier)
            argv = _cmdline(dossier)
            vu = _args_codex(argv)
            if not vu:
                continue
            if _stat(dossier) != (parent, groupe):
                continue  # thread ou processus disparu entre-temps
            commande, modele = vu
            trouves.append({
                'pid': int(dossier.name),
                'groupe': groupe,
                'commande': commande,
                'modele': modele,
                'carte': _carte(dossier, parent) or _carte_par_argv(dossier, parent),
                'racine': _racine(dossier, parent),
                'flux': _flux_stdout(dossier),
            })
        except (OSError, ValueError, IndexError):
            continue
    trouves.sort(key=lambda r: r['pid'])
    return trouves


def _sous_racines():
    """Racines où chercher un run.jsonl (worktrees Kanban et kits du profil).

    Surcharge de banc uniquement : GONA_MC_TERMINAL_RACINES (chemins séparés par ':').
    """
    banc = os.environ.get('GONA_MC_TERMINAL_RACINES')
    if banc:
        return [Path(p) for p in banc.split(os.pathsep) if p]
    return [Path.home() / '.hermes' / 'kanban' / 'boards',
            Path.home() / '.hermes' / 'profiles' / 'gpt5' / 'kits']


def _proc_defaut():
    """Racine /proc lue : /proc en service, surcharge de banc via GONA_MC_TERMINAL_PROC."""
    return os.environ.get('GONA_MC_TERMINAL_PROC') or '/proc'


def dernier_fichier(maintenant=None, racines=None):
    """run.jsonl le plus récent (≤ RECENT_S), ou None. Ignore tout fichier d'un autre compte."""
    maintenant = maintenant or time.time()
    meilleur = None
    for racine in (racines if racines is not None else _sous_racines()):
        try:
            if not racine.is_dir():
                continue
            base = len(racine.parts)
            for dossier, sous, fichiers in os.walk(racine):
                sous[:] = [d for d in sous if d not in ('.git', 'node_modules', 'node')]
                if len(Path(dossier).parts) - base >= 6:
                    sous[:] = []
                if 'run.jsonl' in fichiers:
                    chemin = Path(dossier) / 'run.jsonl'
                    try:
                        st = chemin.stat()
                    except OSError:
                        continue
                    if st.st_uid != os.getuid() or maintenant - st.st_mtime > RECENT_S:
                        continue
                    if meilleur is None or st.st_mtime > meilleur[0]:
                        meilleur = (st.st_mtime, str(chemin))
        except OSError:
            continue
    return meilleur[1] if meilleur else None


def _carte_du_chemin(chemin):
    morceaux = Path(chemin).parts
    for i, m in enumerate(morceaux):
        if m == 'workspaces' and i + 1 < len(morceaux):
            c = morceaux[i + 1]
            if re.fullmatch(r't_[a-zA-Z0-9_-]+', c):
                return c
    return None


def mission(board, carte, cfg=None):
    """Mission vérifiée : ID de carte et titre lu en lecture seule dans le Kanban (jamais inventé)."""
    if not carte:
        return None
    titre = None
    if cfg is not None:
        try:
            import atelier_projection as ap
            with closing(ap._ro(cfg.board_path(board))) as con:
                ligne = con.execute('SELECT title FROM tasks WHERE id = ?', (carte,)).fetchone()
                if ligne and ligne[0]:
                    titre = expurger(ap.expurger(ligne[0], 200), 200)
        except Exception:
            titre = None
    return {'board': board, 'carte': carte, 'titre': titre}


# ------------------------------------------------------------------ événements
def resume_evenement(obj):
    """(genre, texte) pour un événement public, ou None s'il n'est pas dans la liste blanche."""
    if not isinstance(obj, dict):
        return None
    t = obj.get('type')
    if t == 'thread.started':
        return ('session', 'session Codex ouverte')
    if t == 'turn.started':
        return ('tour', 'tour de travail démarré')
    if t == 'turn.completed':
        return ('tour', 'tour de travail terminé')
    if t in ('turn.failed', 'error'):
        detail = ''
        erreur = obj.get('error')
        if isinstance(erreur, dict):
            detail = erreur.get('message') or ''
        detail = expurger(detail or obj.get('message') or '', 80)
        return ('erreur', 'signalé par Codex' + (' : ' + detail if detail else ''))
    if not isinstance(t, str) or not t.startswith('item.'):
        return None
    etat = t.split('.', 1)[1]
    item = obj.get('item')
    if not isinstance(item, dict):
        return None
    genre = item.get('type')
    if genre == 'agent_message':
        if etat != 'completed':
            return None
        texte = expurger(item.get('text'), LONGUEUR_MESSAGE)
        return ('message', texte or 'message')
    if genre == 'command_execution':
        if etat == 'started':
            return ('commande', 'commande en cours…')
        if etat == 'completed':
            code = item.get('exit_code')
            if code is None:
                return ('commande', 'commande terminée')
            return ('commande', 'commande terminée (code %s)' % expurger(code, 6))
        return None
    if genre == 'tool_call':
        outil = expurger(item.get('tool') or 'outil', 24)
        if outil == 'exec':
            return None  # déjà couvert par command_execution
        if etat == 'started':
            return ('outil', 'outil %s · en cours' % outil)
        if etat == 'completed':
            return ('outil', 'outil %s · terminé' % outil)
        return None
    if genre == 'file_change':
        if etat != 'completed':
            return None
        noms = []
        for ch in (item.get('changes') or [])[:4]:
            if isinstance(ch, dict):
                nom = expurger(os.path.basename(str(ch.get('path') or '')), LONGUEUR_NOM)
                if nom:
                    noms.append(nom)
        return ('fichier', 'fichiers touchés : ' + (', '.join(noms) if noms else '—'))
    return None   # reasoning, agent_reasoning, genres inconnus : jamais exposés


class Suivi:
    """Mémoire de lecture du flux d'un run : curseur, événements expurgés, horodatage d'observation."""

    def __init__(self):
        self.verrou = threading.Lock()
        self.cle = None
        self.ino = None
        self.offset = 0
        self.evts = []
        self.debut = None
        self.lu = None

    def _remettre(self, chemin):
        st = os.stat(chemin)
        self.cle = chemin
        self.ino = st.st_ino
        self.offset = 0
        self.evts = []
        self.debut = st.st_ctime
        self.lu = None

    def _lire_lignes(self, morceau, horodatage):
        for brut in morceau.split(b'\n'):
            brut = brut.strip()
            if not brut:
                continue
            try:
                obj = json.loads(brut.decode('utf-8', 'replace'))
            except (ValueError, UnicodeDecodeError):
                continue
            r = resume_evenement(obj)
            if not r:
                continue
            genre, texte = r
            self.evts.append({'id': len(self.evts) + 1, 'ts': horodatage, 'genre': genre, 'texte': texte})
        if len(self.evts) > 400:
            self.evts = self.evts[-400:]

    def lire(self, chemin, maintenant=None):
        """Lit les nouveaux octets du run.jsonl ; premier contact = amorce (ts nul, dernier BACKLOG)."""
        maintenant = maintenant or time.time()
        with self.verrou:
            try:
                st = os.stat(chemin)
            except OSError:
                return []
            if self.cle != chemin or self.ino != st.st_ino:
                self._remettre(chemin)
                try:
                    with open(chemin, 'rb') as f:
                        brut = f.read()
                except OSError:
                    return []
                self.offset = len(brut)
                self._lire_lignes(brut, None)
                self.evts = self.evts[-BACKLOG:]
                # renumérote pour un curseur croissant continu
                for i, e in enumerate(self.evts, 1):
                    e['id'] = i
                self.lu = maintenant
                return list(self.evts)
            if st.st_size < self.offset:
                self.offset = 0          # fichier tronqué : on relit
            if st.st_size == self.offset:
                return []
            try:
                with open(chemin, 'rb') as f:
                    f.seek(self.offset)
                    brut = f.read()
            except OSError:
                return []
            self.offset += len(brut)
            avant = len(self.evts)
            self._lire_lignes(brut, iso(maintenant))
            self.lu = maintenant
            return list(self.evts[avant:])

    def evenements(self, depuis=0):
        with self.verrou:
            return [dict(e) for e in self.evts if e['id'] > depuis]


_SUIVI = Suivi()


def curseur_valide(valeur):
    try:
        return max(0, int(valeur))
    except (TypeError, ValueError):
        return None


def instantane(board='gona', cfg=None, curseur=0, proc_root=None, maintenant=None,
               suivi=None, racines=None):
    """État du terminal : actif / fin / attente + événements nouveaux depuis `curseur`.

    Ne lève pas : une lecture impossible donne un état explicite, jamais une valeur inventée.
    """
    maintenant = maintenant or time.time()
    suivi = suivi or _SUIVI
    proc_root = proc_root or _proc_defaut()
    curseur = curseur if isinstance(curseur, int) and curseur >= 0 else 0
    rep = {'ok': True, 'ts': iso(maintenant), 'etat': 'attente', 'run': None, 'curseur': curseur,
           'evenements': [], 'genre_max': list(GENRES)}
    try:
        runs = decouvrir(proc_root)
    except Exception:
        runs = []
    actif = runs[0] if runs else None
    chemin = None
    if actif and actif.get('racine'):
        candidat = os.path.join(actif['racine'], 'run.jsonl')
        if os.path.isfile(candidat):
            chemin = candidat
    if chemin is None and actif and actif.get('flux'):
        if os.path.isfile(actif['flux']):
            chemin = actif['flux']
    if chemin is None and actif is None:
        try:
            chemin = dernier_fichier(maintenant, racines)
        except OSError:
            chemin = None
    if chemin is None and actif is None:
        rep['etat'] = 'attente'
        return rep
    if chemin is None:
        rep['etat'] = 'actif'
        rep['run'] = {'cle': None, 'carte': actif.get('carte'),
                      'mission': mission(board, actif.get('carte'), cfg),
                      'modele': am.libelle(actif.get('modele')) or None,
                      'debut': None, 'fin': None, 'duree_s': None, 'n': 0, 'flux': False}
        return rep
    try:
        st = os.stat(chemin)
    except OSError:
        rep['etat'] = 'actif' if actif else 'attente'
        if actif:
            rep['run'] = {'cle': None, 'carte': actif.get('carte'), 'mission': mission(
                board, actif.get('carte'), cfg), 'modele': am.libelle(actif.get('modele')),
                'debut': None, 'duree_s': None, 'n': 0, 'flux': False}
        return rep
    suivi.lire(chemin, maintenant)
    evts = suivi.evenements(curseur)
    carte = (actif or {}).get('carte') or _carte_du_chemin(chemin)
    modele = (actif or {}).get('modele') or ''
    if actif:
        etat = 'actif'
    elif maintenant - st.st_mtime <= FIN_S:
        etat = 'fin'
    else:
        etat = 'attente'
    debut = suivi.debut or st.st_ctime
    dernier = suivi.evts[-1]['id'] if suivi.evts else 0
    rep.update(etat=etat, curseur=dernier, evenements=evts[-DERNIER_MAX:])
    rep['run'] = {
        'cle': '%s:%s' % (Path(chemin).parent.name, st.st_ino),
        'carte': carte, 'mission': mission(board, carte, cfg),
        'modele': am.libelle(modele) if modele else None,
        'debut': iso(debut), 'fin': iso(st.st_mtime) if etat == 'fin' else None,
        'duree_s': int(max(0, (st.st_mtime if etat != 'actif' else maintenant) - debut)),
        'n': suivi.evts[-1]['id'] if suivi.evts else 0, 'flux': True,
    }
    return rep
