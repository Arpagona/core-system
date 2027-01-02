"""L'Atelier V2 — mode RÉEL : lecture du Kanban Hermès + commandes via mécanismes Hermès.

- Lecture : `atelier_projection` (SQLite en mode=ro, transaction par board).
- Commandes réelles uniquement, chacune par un mécanisme Hermès existant :
    * consigne  → `mc_task.py reply` (commentaire Kanban natif) puis relecture SQLite ;
    * priorité  → `hermes kanban --board <b> edit <id> --priority N` puis relecture ;
    * ordre de fabrication → `hermes kanban --board <b> create ...` (confirmation exigée) ;
    * validation / refus dans À toi → indisponible ici : la décision humaine se prend
      dans l'onglet « À toi » de Mission Control (session humaine). Aucune simulation.
- Aucun appel de modèle n'est fait par le banc. Les commandes qui réveillent un agent
  réel sont signalées comme telles avant exécution.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import sqlite3
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import atelier_cli
import atelier_modeles as am
import atelier_monde as monde
import atelier_projection as ap

PARIS = ZoneInfo('Europe/Paris')
MC_DIR = Path(os.environ.get('ATELIER_MC_DIR') or (Path.home() / 'projects' / 'gona-mission-control'))
HERMES = shutil.which('hermes') or str(Path.home() / '.local' / 'bin' / 'hermes')


class PontMissionControl:
    """Pont de conversation : le fil Mission Control du profil (API locale, jeton du profil).

    - `appel(chemin, corps)` : appel HTTP à Mission Control (127.0.0.1:8710, certificat du profil) ;
    - `fil(submission)` : relecture en LECTURE SEULE de chat.db pour confirmer le message et la réponse.
    Aucune écriture directe en base : les messages passent par le /api/chat existant de Mission Control,
    donc par le même mécanisme que l'interface de conversation (inference réelle seulement si l'agent répond).
    """

    def __init__(self, base=None, token_file=None, db=None, crt=None):
        self.base = (base or os.environ.get('ATELIER_MC_BASE') or 'https://127.0.0.1:8710').rstrip('/')
        prof = Path(os.environ.get('ATELIER_MC_PROFILE_DIR') or (Path.home() / '.hermes' / 'profiles' / 'gpt5'))
        self.token_file = Path(token_file or os.environ.get('GONA_MC_TOKEN_FILE')
                               or (prof / 'gona-mission-control' / 'token'))
        self.crt = Path(crt or os.environ.get('GONA_MC_TLS_CERT')
                        or (prof / 'gona-mission-control' / 'tls' / 'server.crt'))
        self.db = Path(db or os.environ.get('ATELIER_MC_CHAT_DB')
                       or (prof / 'gona-mission-control' / 'chat.db'))

    def appel(self, chemin, corps=None):
        try:
            token = self.token_file.read_text().strip()
        except OSError:
            return 0, {'error': 'jeton du profil introuvable : pont de conversation indisponible'}
        ctx = None
        if self.base.startswith('https'):
            # Boucle locale uniquement (127.0.0.1) : on épingle le certificat du profil comme mc_task.py,
            # sans désactiver la vérification de la chaîne (cafile = certificat du service).
            ctx = ssl.create_default_context(cafile=str(self.crt) if self.crt.is_file() else None)
            ctx.check_hostname = False
        req = urllib.request.Request(
            self.base + chemin,
            data=None if corps is None else json.dumps(corps).encode('utf-8'),
            headers={'X-MC-Token': token, 'X-Gona': '1', 'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=60, context=ctx) as r:
                return r.status, json.loads(r.read() or b'{}')
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b'{}')
            except ValueError:
                return e.code, {'error': 'refusé (%s)' % e.code}
        except (urllib.error.URLError, OSError, ValueError) as e:
            return 0, {'error': 'Mission Control injoignable (%s)' % type(e).__name__}

    def fil(self, submission):
        """Message portant `submission` + première réponse de l'agent APRÈS lui (lecture seule)."""
        try:
            con = sqlite3.connect(Path(self.db).resolve().as_uri() + '?mode=ro', uri=True, timeout=5)
            con.row_factory = sqlite3.Row
            con.execute('pragma query_only=ON')
        except (sqlite3.Error, OSError) as e:
            return {'verifie': False, 'raison': 'fil Mission Control illisible (%s)' % type(e).__name__}
        try:
            m = con.execute('select conv, role, text, ts from messages where submission=? order by id limit 1',
                            (submission,)).fetchone()
            if not m:
                return {'verifie': False}
            r = con.execute("select text, ts from messages where conv=? and role='assistant' and ts > ? "
                            "order by id limit 1", (m['conv'], m['ts'])).fetchone()
            return {'verifie': True, 'conv': m['conv'],
                    'reponse': ({'text': r['text'], 'at': _iso(r['ts'])} if r else None)}
        except sqlite3.Error as e:
            return {'verifie': False, 'raison': 'fil Mission Control illisible (%s)' % type(e).__name__}
        finally:
            con.close()

POSTS = [(8.0, 8.0), (9.4, 8.7), (10.8, 8.0), (12.2, 8.7)]
TRAVAIL_VERS = {
    'creation': 'créée', 'created': 'créée', 'claimed': 'prise par le worker', 'spawned': 'worker lancé',
    'worker_bound': 'worker lié', 'completed': 'terminée', 'worker_result': 'résultat publié',
    'blocked': 'bloquée', 'unblocked': 'débloquée', 'human_stop_requested': 'arrêt humain demandé',
    'human_stop_killed': 'arrêt humain exécuté', 'reopened': 'rouverte', 'review_requested': 'contrôle demandé',
    'scheduled': 'reprise programmée', 'promoted': 'promue', 'archived': 'archivée',
    'commented': 'commentaire ajouté', 'stagnation_flagged': 'stagnation signalée',
}


def _iso(ts):
    return datetime.fromtimestamp(float(ts), PARIS).isoformat(timespec='seconds')


def slot(zone, i):
    """Position de grille du i-ème objet d'une pièce (identique pour tous les clients)."""
    r = monde.ROOMS[zone]
    if zone == 'production':
        bords = [(7.6, 7.3), (8.8, 7.0), (10.0, 6.9), (11.2, 7.0), (12.4, 7.3),
                 (7.8, 10.2), (9.0, 10.2), (10.2, 10.2), (11.4, 10.2), (12.6, 10.2)]
        return bords[i % len(bords)]
    if zone == 'reception':
        return (r['x0'] + 1.4 + (i % 3) * 1.1, r['y0'] + 0.9 + (i // 3) * 0.85)
    if zone == 'reporte':
        return (r['x0'] + 0.6 + (i % 4) * 0.62, r['y0'] + 0.8 + (i // 4) * 0.55)
    if zone == 'atoi':
        return (r['x0'] + 0.9 + (i % 2) * 0.9, r['y0'] + 0.8 + (i // 2) * 0.8)
    if zone == 'termine':
        return (r['x0'] + 1.2 + (i % 2) * 1.2, r['y0'] + 1.4 + (i // 2) * 1.1)
    return (r['x0'] + 1.0, r['y0'] + 1.0)


class ReelCommandes:
    """Exécute les commandes réelles et journalise chaque tentative."""

    def __init__(self, cfg, pont=None):
        self.cfg = cfg
        self.log = Path(__file__).resolve().parent / 'logs' / 'atelier-commandes.jsonl'
        self.consignes = []
        self.chats = []
        self.derniere_erreur = ''
        self.pont = pont or PontMissionControl()

    # -- journal ----------------------------------------------------------------------------
    def _journaliser(self, entree):
        try:
            self.log.parent.mkdir(parents=True, exist_ok=True)
            with self.log.open('a', encoding='utf-8') as f:
                f.write(json.dumps(entree, ensure_ascii=False) + '\n')
        except OSError:
            pass

    # -- sous-processus -----------------------------------------------------------------------
    # Variables d'un worker Kanban / d'un enfant délégué : le banc est un service pour l'utilisateur,
    # il lance donc les commandes dans le contexte d'une session humaine, pas dans celui du worker.
    ENV_A_RETIRER = ('HERMES_DELEGATED_CHILD_CONTEXT', 'HERMES_KANBAN_TASK', 'HERMES_KANBAN_RUN_ID',
                     'HERMES_KANBAN_CLAIM_LOCK', 'HERMES_KANBAN_GOAL_MODE', 'HERMES_KANBAN_GOAL_MAX_TURNS',
                     'HERMES_KANBAN_BOARD', 'HERMES_KANBAN_DB', 'HERMES_KANBAN_ROOT', 'HERMES_KANBAN_BRANCH',
                     'HERMES_KANBAN_WORKSPACE')

    def _lancer(self, cmd, timeout=60):
        env = dict(os.environ)
        for cle in self.ENV_A_RETIRER:
            env.pop(cle, None)
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
            return p.returncode, (p.stdout or '').strip(), (p.stderr or '').strip()
        except (OSError, subprocess.SubprocessError) as e:
            return 127, '', '%s: %s' % (type(e).__name__, e)

    # -- lecture SQLite -----------------------------------------------------------------------
    def _ro(self, board):
        return ap._ro(self.cfg.board_path(board))

    def _commentaire(self, board, tid, texte):
        con = self._ro(board)
        try:
            for r in con.execute('select id,author,body,created_at from task_comments where task_id=? '
                                 'order by id desc limit 8', (tid,)):
                if (r['body'] or '').strip() == texte.strip():
                    return {'id': r['id'], 'author': r['author'], 'at': _iso(r['created_at'])}
        finally:
            con.close()
        return None

    def _etat_tache(self, board, tid):
        """Statut réel de la carte + présence d'un worker vivant (même règle que la projection)."""
        con = self._ro(board)
        try:
            r = con.execute('select status from tasks where id=?', (tid,)).fetchone()
            if not r:
                return {'status': None, 'worker': False}
            status = r['status']
            worker = False
            if status == 'running':
                run = con.execute('select status,worker_pid,last_heartbeat_at,started_at from task_runs '
                                  'where task_id=? order by id desc limit 1', (tid,)).fetchone()
                if run and run['status'] == 'running' and run['worker_pid']:
                    vivant = False
                    try:
                        os.kill(int(run['worker_pid']), 0)
                        vivant = True
                    except (OSError, ValueError, TypeError):
                        vivant = False
                    dernier = run['last_heartbeat_at'] or run['started_at']
                    frais = bool(dernier and (time.time() - float(dernier)) <= 180)
                    worker = bool(vivant and frais)
            return {'status': status, 'worker': worker}
        except Exception:
            return {'status': None, 'worker': False}
        finally:
            con.close()

    def _priorite(self, board, tid):
        con = self._ro(board)
        try:
            r = con.execute('select priority from tasks where id=?', (tid,)).fetchone()
            return int(r['priority']) if r and r['priority'] is not None else 0
        finally:
            con.close()

    def _nom_agent(self, board, tid, fourni=''):
        """Nom canonique du worker : libellé court du modèle (règle 30/12/2026), jamais le profil.

        Recalculé côté serveur depuis la carte : un client ancien qui enverrait encore
        « gpt5 · t_… » ne peut pas réintroduire le profil ni un id de carte comme nom.
        """
        if not re.fullmatch(r't_[0-9a-f]{8}', str(tid or '')):
            return str(fourni or '')
        try:
            con = self._ro(board)
            try:
                r = con.execute('select model_override, provider_override from tasks where id=?',
                                (tid,)).fetchone()
            finally:
                con.close()
            if r is not None:
                modele = am.effectif(r['model_override'], r['provider_override'])[0]
                return am.nom_worker(modele, tid)
        except (sqlite3.Error, OSError, ap.AtelierError):
            pass
        return str(fourni or '')

    # -- commandes ----------------------------------------------------------------------------
    def commander(self, commande, params, board='gona'):
        if commande == 'consigne':
            return self.consigne(board, params)
        if commande == 'chat':
            return self.chat(board, params)
        if commande == 'priorite':
            return self.priorite(board, params)
        if commande == 'reporter':
            return self.reporter(board, params)
        if commande == 'reprendre':
            return self.reprendre(board, params)
        if commande == 'ordre':
            return self.ordre(board, params)
        if commande in ('valider', 'refuser'):
            return {'ok': False, 'indisponible': True, 'commande': commande,
                    'erreur': 'indisponible ici',
                    'raison': 'La décision humaine se prend dans l’onglet « À toi » de Mission Control '
                              '(session humaine). Le banc ne valide ni ne refuse à la place de Thibaud.',
                    'etat': 'non_executee', 'etat_label': 'décision réservée à l’onglet À toi'}
        return {'ok': False, 'erreur': 'commande inconnue en mode réel : %s' % commande}

    def consigne(self, board, params):
        tid = str(params.get('tache') or '').strip()
        texte = str(params.get('texte') or '').strip()
        if not re.fullmatch(r't_[0-9a-f]{8}', tid):
            return {'ok': False, 'erreur': 'identifiant de carte invalide'}
        if not texte or len(texte) > 4000:
            return {'ok': False, 'erreur': 'consigne vide ou trop longue (4000 caractères maximum)'}
        script = MC_DIR / 'mc_task.py'
        if not script.is_file():
            return {'ok': False, 'erreur': 'mc_task.py introuvable : aucun canal de consigne disponible'}
        rc, out, err = self._lancer([sys.executable, str(script), 'reply', tid, '--text', texte], timeout=90)
        reponse = None
        for ligne in reversed(out.splitlines()):
            ligne = ligne.strip()
            if ligne.startswith('{'):
                try:
                    reponse = json.loads(ligne)
                    break
                except ValueError:
                    continue
        at = _iso(time.time())
        if rc != 0 or not reponse or not reponse.get('ok'):
            self.derniere_erreur = (reponse or {}).get('error') or err or out or 'refus du service'
            entree = {'at': at, 'commande': 'consigne', 'board': board, 'tache': tid, 'ok': False,
                      'erreur': self.derniere_erreur[:300]}
            self._journaliser(entree)
            message = self.derniere_erreur[:300]
            etat, libelle = 'refusee', 'consigne refusée par le service'
            if 'attend une réponse' in message:
                etat = 'en_attente_decision'
                libelle = 'non recevable pour l’instant : la carte attend une décision dans « À toi »'
                message = (message.rstrip('. ') + ' — consigne non déposée : réponds d’abord dans « À toi », '
                           'puis renvoie la consigne.')
            return {'ok': False, 'commande': 'consigne', 'erreur': message,
                    'etat': etat, 'etat_label': libelle}
        commentaire = self._commentaire(board, tid, texte)
        etat_t = self._etat_tache(board, tid)
        if not commentaire:
            etat, libelle = 'incertaine', 'service a accepté mais commentaire non retrouvé dans le Kanban'
        elif etat_t.get('worker'):
            etat, libelle = 'deposee', ('déposée dans le Kanban (commentaire #%d vérifié) — un worker est en cours, '
                                        'prise en compte non confirmée' % commentaire['id'])
        else:
            etat, libelle = 'en_attente', ('en attente — commentaire #%d vérifié, mais aucun worker n’est en cours '
                                           '(carte %s) : la consigne sera lue à la reprise' % (commentaire['id'], etat_t.get('status') or 'inconnue'))
        entree = {'at': at, 'commande': 'consigne', 'board': board, 'tache': tid, 'ok': True,
                  'commentaire': commentaire['id'] if commentaire else None,
                  'service': {k: reponse.get(k) for k in ('ok', 'note', 'resumed', 'state')}}
        self._journaliser(entree)
        cid = len(self.consignes) + 1
        c = {'id': cid, 'monde': 'reel', 'agent': params.get('agent') or '',
             'agent_nom': self._nom_agent(board, tid, params.get('agent_nom')),
             'tache': '%s/%s' % (board, tid), 'texte': texte, 'at': at,
             'etat': etat, 'etat_label': libelle,
             'comment_id': commentaire['id'] if commentaire else None,
             'worker_en_cours': bool(etat_t.get('worker')), 'statut_kanban': etat_t.get('status'),
             'resumed': reponse.get('resumed')}
        self.consignes.append(c)
        return {'ok': True, 'commande': 'consigne', 'etat': c['etat'], 'etat_label': c['etat_label'],
                'comment_id': c['comment_id'], 'commentaire': commentaire, 'tache': c['tache'],
                'resumed': reponse.get('resumed'), 'note_service': reponse.get('note'),
                'confirmation': ('Consigne %s sur %s — commentaire #%s vérifié dans le Kanban. %s'
                                 % ('déposée' if etat == 'deposee' else 'mise en attente', tid,
                                    commentaire['id'] if commentaire else '?',
                                    ('Un worker travaille la carte : il la lira au prochain tour.'
                                     if etat == 'deposee' else
                                     'Aucun worker en cours (carte %s) : elle sera lue à la reprise.'
                                     % (etat_t.get('status') or 'inconnue'))))
                                if commentaire else
                                'Le service a accepté la consigne mais le commentaire n’a pas été retrouvé.'}

    def chat(self, board, params):
        """Conversation contextualisée : message déposé dans le fil Mission Control (pont /api/chat)."""
        texte = ' '.join(str(params.get('texte') or '').split())
        if not texte or len(texte) > 2000:
            return {'ok': False, 'commande': 'chat', 'erreur': 'message vide ou trop long (2000 caractères maximum)',
                    'etat': 'refusee', 'etat_label': 'message refusé'}
        tache = str(params.get('tache') or '').strip()
        if tache and not re.fullmatch(r't_[0-9a-f]{8}', tache):
            tache = ''
        message = ('[Banc L’Atelier — carte %s] %s' % (tache, texte)) if tache else ('[Banc L’Atelier] ' + texte)
        st, ch = self.pont.appel('/api/channels')
        canaux = ch.get('channels') if isinstance(ch, dict) else None
        sid = next((c.get('session') for c in (canaux or [])
                    if isinstance(c, dict) and c.get('session')), None)
        at = _iso(time.time())
        if st != 200 or not sid:
            err = (ch or {}).get('error') or 'aucune session de conversation active'
            self._journaliser({'at': at, 'commande': 'chat', 'board': board, 'tache': tache, 'ok': False,
                               'erreur': str(err)[:300]})
            return {'ok': False, 'commande': 'chat', 'etat': 'refusee', 'etat_label': 'pont de conversation indisponible',
                    'erreur': 'Conversation Mission Control indisponible : %s' % err}
        submission = 'imac-mc-atelier-' + secrets.token_hex(6)
        st2, rep = self.pont.appel('/api/chat', {'id': sid, 'text': message, 'submission_id': submission})
        if st2 != 200 or not (isinstance(rep, dict) and rep.get('ok')):
            err = (rep or {}).get('error') if isinstance(rep, dict) else None
            self._journaliser({'at': at, 'commande': 'chat', 'board': board, 'tache': tache, 'ok': False,
                               'erreur': str(err or 'refus')[:300]})
            return {'ok': False, 'commande': 'chat', 'etat': 'refusee', 'etat_label': 'message refusé par Mission Control',
                    'erreur': 'Mission Control a refusé le message : %s' % (err or ('HTTP %s' % st2))}
        fil = self.pont.fil(submission)
        if fil.get('verifie'):
            etat, libelle = 'deposee', ('message déposé dans la conversation Mission Control (fil relu) — '
                                        'réponse de l’agent pas encore reçue')
        else:
            etat, libelle = 'incertaine', ('Mission Control a accepté le message mais il n’a pas été '
                                           'retrouvé dans le fil')
        c = {'id': len(self.chats) + 1, 'monde': 'reel', 'canal': 'conversation Mission Control',
             'agent': params.get('agent') or '',
             'agent_nom': self._nom_agent(board, tache, params.get('agent_nom')),
             'tache': ('%s/%s' % (board, tache)) if tache else None, 'texte': texte, 'at': at,
             'etat': etat, 'etat_label': libelle, 'submission': submission, 'session': sid,
             'state': rep.get('state'), 'reponse': None, 'reponse_at': None}
        self.chats.append(c)
        del self.chats[:-30]
        self._journaliser({'at': at, 'commande': 'chat', 'board': board, 'tache': tache, 'ok': etat == 'deposee',
                           'submission': submission if fil.get('verifie') else None, 'state': rep.get('state')})
        conf = ('Message déposé dans la conversation Mission Control (fil vérifié) — GONA le lira à son '
                'prochain tour ; sa réponse arrivera dans le fil (elle consomme une inférence réelle).'
                if fil.get('verifie') else
                'Mission Control a accepté le message mais le fil ne le montre pas encore : état incertain.')
        return {'ok': etat == 'deposee', 'commande': 'chat', 'etat': etat, 'etat_label': libelle,
                'submission': submission if fil.get('verifie') else None, 'session': sid,
                'state': rep.get('state'), 'confirmation': conf,
                'erreur': None if etat == 'deposee' else conf}

    def chat_etat(self, submission):
        """État de la conversation : message vérifié ? réponse de l'agent reçue ? (lecture seule du fil)."""
        if not re.fullmatch(r'imac-mc-atelier-[0-9a-f]{12}', str(submission or '')):
            return {'ok': False, 'erreur': 'référence de message invalide'}
        fil = self.pont.fil(submission)
        if not fil.get('verifie'):
            return {'ok': False, 'submission': submission, 'etat': 'inconnue',
                    'etat_label': 'message non retrouvé dans le fil Mission Control',
                    'erreur': fil.get('raison') or 'message absent du fil'}
        rep = fil.get('reponse')
        c = next((x for x in self.chats if x.get('submission') == submission), None)
        if c is not None and rep:
            c['reponse'] = rep['text']
            c['reponse_at'] = rep['at']
            c['etat'] = 'repondue'
            c['etat_label'] = 'réponse de l’agent reçue dans le fil'
        return {'ok': True, 'submission': submission,
                'etat': 'repondue' if rep else 'en_attente',
                'etat_label': ('réponse de l’agent reçue' if rep
                               else 'message déposé — réponse de l’agent pas encore reçue'),
                'reponse': rep['text'] if rep else None, 'reponse_at': rep['at'] if rep else None}

    def reporter(self, board, params):
        """Report réel : `hermes kanban schedule` puis relecture du statut dans SQLite."""
        tid = str(params.get('tache') or '').strip()
        if not re.fullmatch(r't_[0-9a-f]{8}', tid):
            return {'ok': False, 'commande': 'reporter', 'erreur': 'identifiant de carte invalide'}
        etat_t = self._etat_tache(board, tid)
        st = etat_t.get('status')
        if st is None:
            return {'ok': False, 'commande': 'reporter', 'erreur': 'carte introuvable sur le board %s' % board}
        if st == 'scheduled':
            return {'ok': False, 'commande': 'reporter', 'etat': 'non_executee',
                    'etat_label': 'carte déjà reportée', 'erreur': 'Cette carte est déjà reportée.'}
        if etat_t.get('worker') or st == 'running':
            return {'ok': False, 'commande': 'reporter', 'etat': 'refusee', 'etat_label': 'report refusé',
                    'erreur': 'Un worker travaille cette carte : la reporter l’interromprait. Réponds ou arrête-la d’abord.'}
        if st not in ('ready', 'todo'):
            return {'ok': False, 'commande': 'reporter', 'etat': 'refusee', 'etat_label': 'report refusé',
                    'erreur': 'Seule une carte en file (ready/todo) peut être reportée (statut actuel : %s).' % st}
        raison = ' '.join(str(params.get('raison') or '').split())[:160] or \
            'Reporté depuis le banc L’Atelier (test, sans publication).'
        at = _iso(time.time())
        rc, out, err = self._lancer([HERMES, 'kanban', '--board', board, 'schedule', tid, raison], timeout=60)
        st2 = self._etat_tache(board, tid).get('status')
        ok = rc == 0 and st2 == 'scheduled'
        self._journaliser({'at': at, 'commande': 'reporter', 'board': board, 'tache': tid, 'ok': ok,
                           'statut_avant': st, 'statut_apres': st2, 'rc': rc, 'sortie': (out or err)[:200]})
        if not ok:
            return {'ok': False, 'commande': 'reporter', 'etat': 'refusee', 'etat_label': 'report échoué',
                    'erreur': (out or err or ('statut inchangé : %s' % st2))[:300]}
        return {'ok': True, 'commande': 'reporter', 'etat': 'reportee',
                'etat_label': 'carte reportée (statut scheduled relu dans le Kanban)',
                'confirmation': 'Carte %s reportée dans Reporté (statut « scheduled » relu dans le Kanban).' % tid}

    def reprendre(self, board, params):
        """Reprise réelle : `hermes kanban unblock` puis relecture du statut dans SQLite."""
        tid = str(params.get('tache') or '').strip()
        if not re.fullmatch(r't_[0-9a-f]{8}', tid):
            return {'ok': False, 'commande': 'reprendre', 'erreur': 'identifiant de carte invalide'}
        st = self._etat_tache(board, tid).get('status')
        if st is None:
            return {'ok': False, 'commande': 'reprendre', 'erreur': 'carte introuvable sur le board %s' % board}
        if st != 'scheduled':
            return {'ok': False, 'commande': 'reprendre', 'etat': 'refusee', 'etat_label': 'reprise refusée',
                    'erreur': 'Cette carte n’est pas reportée (statut actuel : %s).' % st}
        at = _iso(time.time())
        rc, out, err = self._lancer([HERMES, 'kanban', '--board', board, 'unblock', tid,
                                     '--reason', 'Reprise depuis le banc L’Atelier (test).'], timeout=60)
        st2 = self._etat_tache(board, tid).get('status')
        ok = rc == 0 and st2 in ('ready', 'todo')
        self._journaliser({'at': at, 'commande': 'reprendre', 'board': board, 'tache': tid, 'ok': ok,
                           'statut_avant': st, 'statut_apres': st2, 'rc': rc, 'sortie': (out or err)[:200]})
        if not ok:
            return {'ok': False, 'commande': 'reprendre', 'etat': 'refusee', 'etat_label': 'reprise échouée',
                    'erreur': (out or err or ('statut inchangé : %s' % st2))[:300]}
        return {'ok': True, 'commande': 'reprendre', 'etat': 'reprise',
                'etat_label': 'carte remise en file (%s relu dans le Kanban)' % st2,
                'confirmation': 'Carte %s remise en file (statut « %s » relu dans le Kanban).' % (tid, st2)}

    def priorite(self, board, params):
        tid = str(params.get('tache') or '').strip()
        if not re.fullmatch(r't_[0-9a-f]{8}', tid):
            return {'ok': False, 'erreur': 'identifiant de carte invalide'}
        try:
            n = int(params.get('priorite'))
        except (TypeError, ValueError):
            return {'ok': False, 'erreur': 'priorité invalide'}
        n = max(0, min(100, n))
        ancienne = self._priorite(board, tid)
        at = _iso(time.time())
        rc, out, err = self._lancer([HERMES, 'kanban', '--board', board, 'edit', tid, '--priority', str(n)], timeout=60)
        nouvelle = self._priorite(board, tid)
        ok = rc == 0 and nouvelle == n
        entree = {'at': at, 'commande': 'priorite', 'board': board, 'tache': tid, 'ok': ok,
                  'ancienne': ancienne, 'nouvelle': nouvelle, 'rc': rc, 'sortie': (out or err)[:200]}
        self._journaliser(entree)
        if not ok:
            return {'ok': False, 'commande': 'priorite', 'erreur': (out or err or 'échec de la commande')[:300],
                    'etat': 'refusee', 'etat_label': 'changement de priorité refusé'}
        return {'ok': True, 'commande': 'priorite', 'ancienne': ancienne, 'nouvelle': nouvelle,
                'etat': 'appliquee', 'etat_label': 'priorité appliquée et relue dans le Kanban',
                'confirmation': 'Priorité de %s : %s → %s (relue dans le Kanban).' % (tid, ancienne, nouvelle)}

    def ordre(self, board, params):
        titre = ' '.join(str(params.get('titre') or '').split())[:160]
        if len(titre) < 4:
            return {'ok': False, 'erreur': 'titre d’ordre de fabrication trop court (4 caractères minimum)'}
        if params.get('confirmation') is not True:
            return {'ok': False, 'confirmation_requise': True,
                    'erreur': 'créer un ordre réel lance un worker réel : une confirmation explicite est exigée',
                    'etat': 'non_executee', 'etat_label': 'confirmation requise'}
        corps = str(params.get('corps') or '')
        corps = corps.strip() or ('Ordre de fabrication créé depuis le bureau de réception de L’Atelier (banc de test). '
                                  'Aucune publication externe. Rendre compte en commentaire puis terminer.')
        cmd = [HERMES, 'kanban', '--board', board, 'create', titre, '--body', corps,
               '--assignee', str(params.get('assignee') or 'gpt5'), '--tenant', 'arpagona',
               '--created-by', 'atelier-banc', '--json']
        at = _iso(time.time())
        rc, out, err = self._lancer(cmd, timeout=60)
        m = re.search(r't_[0-9a-f]{8}', out or '')
        entree = {'at': at, 'commande': 'ordre', 'board': board, 'titre': titre, 'ok': bool(rc == 0 and m),
                  'rc': rc, 'sortie': (out or err)[:200]}
        self._journaliser(entree)
        if rc != 0 or not m:
            return {'ok': False, 'commande': 'ordre', 'erreur': (err or out or 'échec de la création')[:300],
                    'etat': 'refusee', 'etat_label': 'création refusée'}
        tid = m.group(0)
        return {'ok': True, 'commande': 'ordre', 'tache': '%s/%s' % (board, tid), 'titre': titre,
                'etat': 'creee', 'etat_label': 'ordre créé dans le Kanban ; un worker réel sera lancé',
                'confirmation': 'Ordre de fabrication %s créé dans le board %s. Un agent réel sera lancé par le répartiteur.' % (tid, board)}


# -- normalisation de la projection vers le schéma commun de la scène -------------------------
def snapshot_reel(registre, commandes, board, tenant=None, responsable=None, now=None):
    now = now or time.time()
    s = ap.snapshot(registre, tenant=tenant, responsable=responsable, now=now, frais=True)
    cl = ap.closes(registre, generation=s['generation'], statut='done', limite=3, now=now,
                   tenant=tenant, responsable=responsable)
    decisions = ap.decisions_atoi(registre.cfg)
    cartes = s['cartes_ouvertes']
    taches, agents = [], []
    par_zone = {}
    for c in cartes:
        zone = c['zone']
        if zone in ('exception', 'archive'):
            zone = 'reporte'
        idx = par_zone.get(zone, 0)
        par_zone[zone] = idx + 1
        etat_label = c['qualifier']
        badges = list(c['badges'])
        if c['zone'] == 'exception':
            badges.append('exception')
        if c['zone'] == 'archive':
            badges.append('archive')
        etapes = []
        if c.get('plan') and c['plan'].get('steps'):
            etapes = [{'label': e['label'], 'fait': bool(e['done'])} for e in c['plan']['steps']]
        else:
            etapes = [{'label': 'plan non annoncé (information indisponible)', 'fait': False}]
        progression = None
        if c.get('plan') and c['plan'].get('total'):
            progression = {'faites': c['plan']['faites'], 'total': c['plan']['total']}
        historique = [{'at': e.get('at'), 'kind': e.get('kind'), 'texte': TRAVAIL_VERS.get(e.get('kind'), e.get('kind'))}
                      for e in (c.get('journal') or [])]
        actions = ['consigne', 'priorite'] if c['agent'].get('profil') else ['priorite']
        statut_brut = c['raw']['status']
        if zone == 'atoi':
            actions.append('ouvrir_atoi')
        # Report réel : file (ready/todo) hors dossier À toi ; reprise : carte déjà reportée (scheduled).
        if statut_brut in ('ready', 'todo') and zone != 'atoi':
            actions.append('reporter')
        if statut_brut == 'scheduled':
            actions.append('reprendre')
        taches.append({
            'key': c['key'], 'id': c['id'], 'board': c['board'], 'titre': c['titre'],
            'zone': zone, 'etat': c['raw']['status'], 'etat_label': etat_label,
            'pos': list(slot(zone, idx)), 'porteur': None, 'priorite': c.get('priorite') or 0,
            'etapes': etapes, 'progression': progression,
            'agent_id': ('reel-' + c['id']) if zone == 'production' else None,
            'modele': c['agent'].get('modele_libelle'), 'origine': 'Kanban Hermès · board ' + board,
            'lot': c['lot'], 'badges': badges, 'actions': actions, 'disparue': False,
            'decisions': decisions.get(c['id'], []),
            'historique': historique, 'brut': {
                'status': c['raw']['status'], 'block_kind': c['raw']['block_kind'],
                'qualifier': c['qualifier'], 'raison': c.get('raison') or '',
                'dependances_ouvertes': c.get('dependances_ouvertes') or 0,
                'tentative': c.get('tentative'), 'preuves': c.get('preuves') or 0,
                'resultat': c.get('resultat'), 'a_controler': c.get('a_controler'),
                'echeance': c.get('echeance'), 'zone_source': c['zone'],
            },
        })
        if zone == 'production':
            k = len(agents)
            poste = POSTS[k % len(POSTS)]
            t = c.get('tentative') or {}
            confirme = bool(t.get('activite_confirmee'))
            profil = c['agent'].get('profil') or 'inconnu'
            # Nom du worker : modèle qui le motorise + carte (règle Thibaud 30/12/2026), jamais le profil.
            modele_id = c['agent'].get('modele_effectif') or am.DEFAUT_MODELE
            modele_libelle = c['agent'].get('modele_libelle') or am.libelle(modele_id)
            agents.append({
                'id': 'reel-' + c['id'], 'nom': am.nom_worker(modele_id, c['id']),
                'role': am.role_worker(modele_id), 'modele': modele_libelle,
                'modele_id': modele_id, 'modele_source': c['agent'].get('modele_source'),
                'fournisseur': c['agent'].get('fournisseur_effectif'),
                'profil': profil,
                'etat': 'travail' if confirme else 'attente',
                'etat_label': ('activité confirmée par le signal réel du run' if confirme
                               else 'activité non confirmée — signal absent ou périmé'),
                'zone': 'production', 'pos': list(poste), 'cible': list(poste),
                'tache': c['key'], 'consigne': None, 'run': t.get('run'),
                'dernier_signal': t.get('dernier_signal'),
            })
    # Quai d'expédition : les 3 derniers livrés seulement (pas d'accumulation).
    for i, c in enumerate(cl['cartes']):
        taches.append({
            'key': c['key'], 'id': c['id'], 'board': c['board'], 'titre': c['titre'],
            'zone': 'termine', 'etat': 'done', 'etat_label': 'livré — expédié vers les archives',
            'pos': list(slot('termine', i)), 'porteur': None, 'priorite': c.get('priorite') or 0,
            'etapes': [{'label': 'livrée', 'fait': True}], 'progression': None, 'agent_id': None,
            'modele': c['agent'].get('modele_libelle'), 'origine': 'Kanban Hermès · board ' + board,
            'lot': c['lot'], 'badges': list(c['badges']) + ['livré'], 'actions': [],
            'disparue': False,
            'historique': [{'at': e.get('at'), 'kind': e.get('kind'),
                            'texte': TRAVAIL_VERS.get(e.get('kind'), e.get('kind'))}
                           for e in (c.get('journal') or [])],
            'brut': {'status': 'done', 'resultat': c.get('resultat'), 'zone_source': 'termine'},
        })
    try:
        cli = atelier_cli.agent_astra_cli(board, taches, registre.cfg)
    except Exception:
        cli = None  # Une défaillance de /proc ne doit pas masquer le Kanban.
    if cli:
        agents.append(cli)
    vedette = None
    for t in taches:
        if t['zone'] == 'production' and re.search(r'reel', t['titre'], re.I):
            vedette = t['key']
            break
    compteurs = dict(s['compteurs_portee']['zones'])
    return {
        'ok': True, 'monde': 'reel', 'demo': False, 'board': board,
        'etiquette': 'RÉEL — Kanban Hermès (board %s) ; lecture seule, commandes via mécanismes Hermes' % board,
        'bandeau': 'Données réelles du Kanban Hermès. Les animations ne sont pas une preuve d’activité : '
                   'seul l’état « activité confirmée » repose sur un signal réel du worker.',
        'temps_serveur': s['temps_serveur'], 'curseur': etat_curseur(registre, board),
        'generation': s['generation'],
        'agents': agents, 'taches': taches, 'consignes': list(commandes.consignes),
        'chats': list(getattr(commandes, 'chats', []) or []),
        'journal': [{'at': e.get('at'), 'kind': e.get('kind'), 'tache': e.get('tache'),
                     'texte': e.get('texte') or e.get('kind')} for e in commandes.consignes[-10:]],
        'phase': None,
        'info': {
            'reel': True, 'vedette': vedette,
            'atoi_url': os.environ.get('ATELIER_ATOI_URL') or 'https://gona.arpagona.com/',
            'compteurs': {'zones': {k: compteurs.get(k, 0) for k in monde.ROOMS},
                          'total': sum(compteurs.get(k, 0) for k in monde.ROOMS),
                          'exception': compteurs.get('exception', 0), 'archive': compteurs.get('archive', 0),
                          'termine_total': cl['total_closes'],
                          'termine_affiches': len(cl['cartes'])},
            'completude': s['completude'], 'curseurs': s['curseurs'],
            'a_controler': s['compteurs_portee'].get('a_controler', 0),
            'liste': [{'key': c['key'], 'titre': c['titre'], 'zone': c['zone'], 'etat_label': c['qualifier']}
                      for c in cartes],
        },
    }


def etat_curseur(registre, board):
    """Curseur des événements réels : max(task_events.id) du board, relu à chaque appel."""
    try:
        con = ap._ro(registre.cfg.board_path(board))
        try:
            return int(con.execute('select coalesce(max(id),0) m from task_events').fetchone()['m'])
        finally:
            con.close()
    except (sqlite3.Error, OSError):
        return 0


def evenements_reels(registre, board, apres, limite=200):
    """Événements réels après `apres` : rejouables depuis le journal durable (aucune perte)."""
    con = ap._ro(registre.cfg.board_path(board))
    try:
        lignes = con.execute('select id,task_id,run_id,kind,created_at from task_events '
                             'where id > ? order by id limit ?', (int(apres), int(limite))).fetchall()
        max_id = con.execute('select coalesce(max(id),0) m from task_events').fetchone()['m']
        return ([{'id': r['id'], 'task_id': r['task_id'], 'run_id': r['run_id'], 'kind': r['kind'],
                  'at': _iso(r['created_at']) if r['created_at'] else None} for r in lignes],
                int(max_id))
    finally:
        con.close()
