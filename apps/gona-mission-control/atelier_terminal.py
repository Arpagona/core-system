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

import hashlib
import json
import os
import re
import stat
import threading
import time
import uuid
from collections import deque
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
TAILLE_MAX = 64 * 1024 * 1024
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
    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_size > TAILLE_MAX:
        return None
    return cible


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
                        st = chemin.lstat()
                    except OSError:
                        continue
                    if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid()
                            or st.st_size > TAILLE_MAX or maintenant - st.st_mtime > RECENT_S):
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


def _reference(board, carte, chemin, fiche):
    """Le paramètre HTTP board ne prouve pas l'origine du run. Exiger aussi son workspace."""
    if not fiche or not fiche['titre'] or board not in ('gona', 'default'):
        return None
    for parent in Path(chemin).resolve().parents:
        if parent.parent.name == 'workspaces':
            if parent.parts[-4:] == ('boards', board, 'workspaces', carte):
                return board + '/' + carte
            break
    return None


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
        detail = detail or obj.get('message')
        detail = expurger(detail, 80) if isinstance(detail, str) else ''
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
        if not isinstance(item.get('text'), str):
            return None
        texte = expurger(item['text'], LONGUEUR_MESSAGE)
        return ('message', texte or 'message')
    if genre == 'command_execution':
        if etat == 'started':
            return ('commande', 'commande en cours…')
        if etat == 'completed':
            code = item.get('exit_code')
            if type(code) is not int:
                return ('commande', 'commande terminée')
            return ('commande', 'commande terminée (code %s)' % expurger(code, 6))
        return None
    if genre == 'tool_call':
        outil = item.get('tool')
        if not isinstance(outil, str) or not re.fullmatch(r'[a-zA-Z0-9_.-]{1,64}', outil):
            return None
        outil = expurger(outil, 24)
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
        if not isinstance(item.get('changes'), list):
            return None
        for ch in item['changes'][:4]:
            if isinstance(ch, dict) and isinstance(ch.get('path'), str):
                nom = expurger(os.path.basename(str(ch.get('path') or '')), LONGUEUR_NOM)
                if nom:
                    noms.append(nom)
        return ('fichier', 'fichiers touchés : ' + (', '.join(noms) if noms else '—'))
    return None   # reasoning, agent_reasoning, genres inconnus : jamais exposés


class Suivi:
    """Un instantané atomique par lecture. La clé opaque identifie une génération
    du journal, y compris après rotation, troncature ou redémarrage du serveur.
    Les ids sont strictement croissants dans cette génération, même après éviction.
    """

    def __init__(self):
        self.verrou = threading.Lock()
        self.source = None
        self.offset = 0

    def _nouvelle_session(self, debut):
        self.cle = uuid.uuid4().hex
        self.debut = debut
        self.dernier = 0
        self.evts = deque(maxlen=400)
        self.fin = False

    @staticmethod
    def _empreinte(f, offset):
        # Détecte aussi une réécriture en place suivie d’une repousse entre sondages.
        taille = min(256, offset)
        f.seek(offset - taille)
        return hashlib.sha256(f.read(taille)).digest()

    def lire(self, chemin, maintenant, pid, curseur):
        # Une seule ouverture pour le contrôle propriétaire, les octets et les métadonnées.
        def ouvrir(nom, flags):
            return os.open(nom, flags | os.O_NOFOLLOW | os.O_NONBLOCK)

        with self.verrou, open(chemin, 'rb', opener=ouvrir) as f:
            st = os.fstat(f.fileno())
            if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid()
                    or st.st_size > TAILLE_MAX):
                raise PermissionError
            source = (chemin, st.st_dev, st.st_ino)
            remplace = (source != self.source or st.st_size < self.offset
                        or self._empreinte(f, self.offset) != self.empreinte)
            nouveau = remplace or (pid is not None and pid != self.pid)
            if nouveau:
                self.source = source
                self.pid = pid
                self._nouvelle_session(st.st_ctime)
                # Deux processus peuvent écrire successivement dans le même
                # fichier en ajout. Ne jamais republier le préfixe du premier.
                if remplace:
                    self.offset = 0
                    self.empreinte = self._empreinte(f, 0)
            f.seek(self.offset)
            # Une ligne incomplète sera relue au prochain sondage, sans conserver de brut.
            limite = st.st_size
            ts = None if nouveau else iso(maintenant)
            while self.offset < limite:
                ligne = f.readline(limite - self.offset)
                if not ligne.endswith(b'\n'):
                    break
                self.offset += len(ligne)
                if not ligne.strip():
                    continue
                self.fin = False
                try:
                    obj = json.loads(ligne)
                except (ValueError, RecursionError):
                    continue
                if not isinstance(obj, dict):
                    continue
                if obj.get('type') == 'thread.started' and self.dernier:
                    self._nouvelle_session(maintenant)
                self.fin = obj.get('type') in ('turn.completed', 'turn.failed')
                resume = resume_evenement(obj)
                if resume:
                    self.dernier += 1
                    genre, texte = resume
                    self.evts.append(dict(id=self.dernier, cle=self.cle, ts=ts,
                                          genre=genre, texte=texte))
            self.empreinte = self._empreinte(f, self.offset)
            if nouveau:
                while len(self.evts) > BACKLOG:
                    self.evts.popleft()
            evenements = [dict(e) for e in self.evts if e['id'] > curseur][-DERNIER_MAX:]
            fin = self.fin and self.offset == limite and 0 <= maintenant - st.st_mtime <= FIN_S
            return self.cle, self.debut, st.st_mtime, self.dernier, evenements, fin


_SUIVI = Suivi()


def curseur_valide(valeur):
    try:
        return max(0, int(valeur))
    except (TypeError, ValueError):
        return None


def instantane(board='gona', cfg=None, curseur=0, proc_root=None, maintenant=None,
               suivi=None, racines=None):
    """État du terminal : actif / fin / attente + événements nouveaux depuis `curseur`.

    run.cle et evenements[].cle identifient la même génération. Le client
    repart à curseur zéro si la clé change. run.ref vaut board/carte uniquement
    quand la carte existe et que le workspace confirme aussi son tableau.
    ts sur les événements indique l'observation, null pour l'amorce.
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
    # Le flux du processus prévaut sur un ancien run.jsonl du même répertoire.
    chemin = actif.get('flux') if actif else None
    if actif and not chemin and actif.get('racine'):
        chemin = os.path.join(actif['racine'], 'run.jsonl')
    if not actif:
        chemin = dernier_fichier(maintenant, racines)
    workspace = _carte_du_chemin(chemin) if chemin else None
    carte = (actif or {}).get('carte') or workspace
    modele = (actif or {}).get('modele')
    run = dict(cle=None, carte=carte, mission=mission(board, carte, cfg), ref=None,
               modele=am.LIBELLES.get(modele, am.INCONNU), debut=None, fin=None,
               duree_s=None, n=0, flux=False)
    if actif:
        rep.update(etat='actif', run=run)
    if not chemin or (workspace and workspace != carte):
        return rep
    try:
        cle, debut, modif, dernier, evts, fin = suivi.lire(
            chemin, maintenant, (actif or {}).get('pid'), curseur)
    except OSError:
        return rep
    # Une date de modification récente ou une disparition de processus ne suffit pas.
    etat = 'actif' if actif else ('fin' if fin else 'attente')
    run.update(cle=cle, debut=iso(debut), fin=iso(modif) if etat == 'fin' else None,
               duree_s=int(max(0, (maintenant if actif else modif) - debut)),
               n=dernier, flux=True,
               ref=_reference(board, carte, chemin, run['mission']))
    rep.update(etat=etat, run=run, curseur=dernier, evenements=evts)
    return rep
