#!/usr/bin/env python3
"""L'Atelier V2 — banc de test jouable (monde DÉMO simulé + mode RÉEL Kanban).

Routes :
  GET  /                                  scène 2D (PixiJS local)
  GET  /api/atelier/health                état du banc
  GET  /api/atelier/snapshot?monde=&board= état initial (démo ou réel)
  GET  /api/atelier/events?monde=&board=&apres=   flux SSE (état → événements réels)
  POST /api/atelier/cmd                   commandes réelles (jeton X-Atelier-Token requis)
  GET  /api/atelier/closes                pagination des cartes closes (lecture porte 3)

Le mode DÉMO ne touche à rien : aucune écriture Kanban, aucun appel de modèle.
Le mode RÉEL lit le Kanban Hermès en lecture seule et n'écrit que par les mécanismes
Hermes existants (mc_task.py, hermes kanban edit/create). Aucune publication externe.

Lancement :
    python3 atelier_bench.py --port 8791 [--hote 0.0.0.0]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))

import atelier_monde as monde  # noqa: E402
import atelier_projection as ap  # noqa: E402
import atelier_reel as reel  # noqa: E402

WEB = Path(__file__).resolve().parent / 'web'
STATIQUES = {
    '/': ('atelier.html', 'text/html; charset=utf-8'),
    '/atelier.html': ('atelier.html', 'text/html; charset=utf-8'),
    '/atelier.js': ('atelier.js', 'application/javascript; charset=utf-8'),
    '/atelier.css': ('atelier.css', 'text/css; charset=utf-8'),
    '/vendor/pixi.min.js': ('vendor/pixi.min.js', 'application/javascript; charset=utf-8'),
    '/atelier-logo.png': ('atelier-logo.png', 'image/png'),
}
MAX_REQUETE = 16384
MONDES = ('demo', 'reel')


class Banc:
    """État partagé par toutes les requêtes du banc."""

    CID_TTL_S = 600      # durée pendant laquelle une commande rejouée (cid) reçoit la même réponse
    CID_MAX = 300        # borne mémoire du cache d'idempotence

    def __init__(self, cfg, token=None, mode_reel=True):
        self.cfg = cfg
        self.token = token
        self.mode_reel = mode_reel
        self.registres = {b: ap.Registre(cfg, b) for b in ap.BOARDS}
        self.demo = monde.MondeDemo()
        self.commandes = reel.ReelCommandes(cfg)
        self._ticker = None
        self._cid = {}               # cid -> (horodatage, réponse) : idempotence des commandes
        self._cid_verrou = threading.Lock()

    def registre(self, board):
        if board not in self.registres:
            raise ap.AtelierError('Board inconnu : %s' % board)
        return self.registres[board]

    def demarrer_ticker(self):
        if self._ticker:
            return
        def boucle():
            while True:
                try:
                    self.demo.tick()
                except Exception as e:  # le monde démo ne doit jamais arrêter le serveur
                    sys.stderr.write('[banc] tick démo : %r\n' % (e,))
                time.sleep(0.4)
        self._ticker = threading.Thread(target=boucle, daemon=True)
        self._ticker.start()

    # -- lecture ------------------------------------------------------------------------------
    def instantane(self, mon, board, tenant=None, responsable=None):
        if mon == 'demo':
            s = self.demo.snapshot()
            s['info']['commandes_possibles'] = ['consigne', 'priorite', 'valider', 'refuser', 'ordre',
                                                'reporter', 'reprendre']
            return s
        if mon == 'reel':
            if not self.mode_reel:
                raise ap.AtelierError('Mode réel coupé sur ce banc')
            return reel.snapshot_reel(self.registre(board), self.commandes, board, tenant=tenant,
                                      responsable=responsable)
        raise ap.AtelierError('Monde inconnu : %s (attendu : demo ou reel)' % mon)

    def commande(self, corps):
        """Exécute une commande. Un `cid` client (8-64 caractères) rend l'envoi idempotent : rejouer la même
        commande dans les 10 minutes renvoie la réponse d'origine (champ `rejoue: true`) sans ré-exécuter.
        Les envois portant un cid sont sérialisés : deux requêtes simultanées du même cid n'exécutent qu'une fois."""
        if not isinstance(corps, dict):
            return {'ok': False, 'erreur': 'objet JSON attendu'}
        cid = str(corps.get('cid') or '').strip()
        if not re.fullmatch(r'[A-Za-z0-9_.-]{8,64}', cid):
            return self._executer(corps)
        with self._cid_verrou:
            maintenant = time.time()
            self._cid = {k: v for k, v in self._cid.items() if maintenant - v[0] < self.CID_TTL_S}
            if cid in self._cid:
                rep = dict(self._cid[cid][1])
                rep['rejoue'] = True
                return rep
            rep = self._executer(corps)
            self._cid[cid] = (maintenant, dict(rep))
            if len(self._cid) > self.CID_MAX:
                for k in sorted(self._cid, key=lambda k: self._cid[k][0])[:len(self._cid) - self.CID_MAX]:
                    self._cid.pop(k, None)
            return rep

    def _executer(self, corps):
        mon = corps.get('monde')
        board = corps.get('board') or 'gona'
        nom = corps.get('commande')
        if mon == 'demo':
            return self.demo.commander(nom, corps)
        if mon == 'reel':
            if not self.mode_reel:
                return {'ok': False, 'erreur': 'mode réel coupé sur ce banc'}
            return self.commandes.commander(nom, corps, board=board)
        return {'ok': False, 'erreur': 'monde inconnu : %s' % mon}


class Handler(BaseHTTPRequestHandler):
    server_version = 'AtelierBanc/2'
    banc = None  # injecté par main()
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *args):
        sys.stderr.write('[banc] %s %s\n' % (self.command, self.path.split('?')[0]))

    # -- sortie --------------------------------------------------------------------------------
    def _envoyer(self, code, corps, type_='application/json; charset=utf-8', entetes=None):
        if isinstance(corps, (dict, list)):
            corps = json.dumps(corps, ensure_ascii=False, separators=(',', ':')).encode()
        elif isinstance(corps, str):
            corps = corps.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', type_)
        self.send_header('Content-Length', str(len(corps)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Atelier', 'banc-v2')
        for k, v in (entetes or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(corps)

    def _erreur(self, code, message):
        self._envoyer(code, {'ok': False, 'erreur': message})

    def do_HEAD(self):
        self.do_GET()

    # -- lecture --------------------------------------------------------------------------------
    def do_GET(self):
        try:
            self._traiter()
        except ap.AtelierError as e:
            self._erreur(409, str(e))
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            sys.stderr.write('[banc] erreur interne : %r\n' % (e,))
            try:
                self._erreur(500, 'Erreur interne du banc.')
            except OSError:
                pass

    def _traiter(self):
        url = urlparse(self.path)
        route = url.path
        if len(self.path) > 2048:
            return self._erreur(414, 'Requête trop longue.')
        q = parse_qs(url.query, keep_blank_values=False)

        def arg(nom, defaut=None):
            v = (q.get(nom) or [defaut])[0]
            return v if v not in ('', None) else defaut

        if route == '/favicon.ico':
            return self._envoyer(204, b'', 'image/x-icon')
        if route in STATIQUES:
            nom, type_ = STATIQUES[route]
            fichier = WEB / nom
            if not fichier.is_file():
                return self._erreur(404, 'Fichier absent.')
            return self._envoyer(200, fichier.read_bytes(), type_)
        if route == '/api/atelier/health':
            return self._envoyer(200, {
                'ok': True, 'banc': 'atelier-v2', 'porte': 5, 'mondes': list(MONDES),
                'mode_reel': bool(self.banc.mode_reel), 'boards': list(ap.BOARDS),
                'token_requis_pour_commandes': bool(self.banc.token),
                'demo': 'simulation locale, aucun agent réel, aucune écriture Kanban',
            })
        if route == '/api/atelier/chat':
            # État d'un message de conversation : contenu privé du fil → jeton du banc exigé.
            attendu = self.banc.token
            fourni = self.headers.get('X-Atelier-Token') or ''
            if attendu and not secrets.compare_digest(str(fourni), str(attendu)):
                return self._erreur(403, 'Jeton du banc requis pour lire l’état d’une conversation.')
            if not self.banc.mode_reel:
                return self._erreur(409, 'Mode réel coupé sur ce banc.')
            return self._envoyer(200, self.banc.commandes.chat_etat(arg('submission')))
        if route == '/api/atelier/snapshot':
            mon = arg('monde', 'demo')
            board = arg('board', 'gona')
            return self._envoyer(200, self.banc.instantane(mon, board, tenant=arg('tenant'),
                                                           responsable=arg('responsable')))
        if route == '/api/atelier/closes':
            board = arg('board', 'gona')
            reg = self.banc.registre(board)
            data = ap.closes(reg, generation=arg('generation'), statut=arg('statut', 'tous'),
                             apres=arg('apres'), limite=arg('limite', 100),
                             tenant=arg('tenant'), responsable=arg('responsable'), zone=arg('zone'))
            return self._envoyer(200, data)
        if route == '/api/atelier/events':
            return self._sse(arg('monde', 'demo'), arg('board', 'gona'), arg('apres'))
        return self._erreur(404, 'Route inconnue.')

    # -- flux SSE -------------------------------------------------------------------------------
    def _sse(self, mon, board, apres_brut):
        if mon not in MONDES:
            return self._erreur(409, 'Monde inconnu.')
        if mon == 'reel' and not self.banc.mode_reel:
            return self._erreur(409, 'Mode réel coupé sur ce banc.')
        try:
            apres = int(apres_brut) if apres_brut is not None else None
        except ValueError:
            return self._erreur(409, 'Curseur invalide.')
        if apres is None:
            entete = self.headers.get('Last-Event-ID')
            try:
                apres = int(entete) if entete else 0
            except ValueError:
                apres = 0
        if mon == 'reel':
            apres = max(apres, 0)
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Connection', 'close')
        self.send_header('X-Accel-Buffering', 'no')
        self.end_headers()
        self.close_connection = True

        def ecrire(txt):
            self.wfile.write(txt.encode('utf-8'))
            self.wfile.flush()

        try:
            ecrire('retry: 2000\n\n')
            dernier_ping = time.time()
            while True:
                if mon == 'demo':
                    evts, cur = self.banc.demo.events_apres(apres)
                else:
                    reg = self.banc.registre(board)
                    evts, cur = reel.evenements_reels(reg, board, apres)
                for e in evts:
                    apres = e['id']
                    charge = dict(e)
                    charge['monde'] = mon
                    charge['board'] = board
                    ecrire('id: %d\nevent: change\ndata: %s\n\n' % (e['id'], json.dumps(charge, ensure_ascii=False)))
                if len(evts) >= 200:
                    ecrire('event: resync\ndata: {"raison":"rattrapage volumineux"}\n\n')
                if time.time() - dernier_ping > 10:
                    ecrire('event: ping\ndata: {"t": %d}\n\n' % int(time.time()))
                    dernier_ping = time.time()
                if not evts:
                    # garde la connexion vivante et détecte la fermeture du client
                    time.sleep(0.35 if mon == 'demo' else 1.2)
                else:
                    time.sleep(0.05)
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    # -- commandes (écriture) ---------------------------------------------------------------------
    def do_POST(self):
        url = urlparse(self.path)
        if url.path != '/api/atelier/cmd':
            return self._erreur(405, 'Seule /api/atelier/cmd accepte POST.')
        try:
            longueur = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            longueur = -1
        if longueur < 0 or longueur > MAX_REQUETE:
            return self._erreur(413, 'Corps de requête trop long.')
        brut = self.rfile.read(longueur) if longueur else b''
        attendu = self.banc.token
        if attendu:
            fourni = self.headers.get('X-Atelier-Token') or ''
            if not secrets.compare_digest(str(fourni), str(attendu)):
                return self._erreur(403, 'Jeton du banc requis pour une commande (X-Atelier-Token).')
        try:
            corps = json.loads(brut.decode('utf-8') or '{}')
        except (ValueError, UnicodeDecodeError):
            return self._erreur(400, 'JSON illisible.')
        if not isinstance(corps, dict):
            return self._erreur(400, 'Objet JSON attendu.')
        try:
            rep = self.banc.commande(corps)
        except Exception as e:  # ne jamais laisser une trace vers le client
            sys.stderr.write('[banc] commande : %r\n' % (e,))
            rep = {'ok': False, 'erreur': 'erreur interne de la commande'}
        code = 200
        return self._envoyer(code, rep)

    def _refuser(self):
        return self._erreur(405, 'Méthode non autorisée sur cette route.')

    do_PUT = _refuser
    do_PATCH = _refuser
    do_DELETE = _refuser
    do_OPTIONS = _refuser


def jeton_par_defaut():
    """Jeton de commande du banc : env ATELIER_BENCH_TOKEN, sinon fichier local (créé au besoin)."""
    env = os.environ.get('ATELIER_BENCH_TOKEN')
    if env:
        return env
    fichier = Path(os.environ.get('ATELIER_BENCH_TOKEN_FILE')
                   or (Path.home() / '.hermes' / 'profiles' / 'gpt5' / 'cache' / 'atelier-bench-token'))
    try:
        if fichier.is_file():
            j = fichier.read_text().strip()
            if j:
                return j
        fichier.parent.mkdir(parents=True, exist_ok=True)
        j = secrets.token_hex(12)
        fichier.write_text(j, encoding='utf-8')
        try:
            fichier.chmod(0o600)
        except OSError:
            pass
        return j
    except OSError:
        return secrets.token_hex(12)


def main(argv=None):
    ap_ = argparse.ArgumentParser(description="Banc de test L'Atelier V2 (démo + réel)")
    ap_.add_argument('--port', type=int, default=8791)
    ap_.add_argument('--hote', default='127.0.0.1')
    ap_.add_argument('--token', default=None, help='jeton des commandes (défaut : fichier local)')
    ap_.add_argument('--sans-reel', action='store_true', help='coupe les commandes et la lecture réelles')
    args = ap_.parse_args(argv)
    cfg = ap.Config.defaut()
    token = args.token if args.token is not None else jeton_par_defaut()
    Handler.banc = Banc(cfg, token=token, mode_reel=not args.sans_reel)
    Handler.banc.demarrer_ticker()
    srv = ThreadingHTTPServer((args.hote, args.port), Handler)
    srv.daemon_threads = True
    sys.stderr.write("[banc] L'Atelier V2 — http://%s:%d/ — jeton de commande lu dans "
                     "ATELIER_BENCH_TOKEN ou ~/.hermes/profiles/gpt5/cache/atelier-bench-token\n"
                     % (args.hote, args.port))
    sys.stderr.flush()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == '__main__':
    main()
