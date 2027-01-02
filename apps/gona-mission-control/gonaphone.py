"""GONA Phone — accès privé de Thibaud à l'émulateur Android dédié (GONA Phone, Ryzen).

Principes, vérifiés par `tests/test_gonaphone.py` :
- un seul appareil : le numéro de série est fixé par la configuration (`GONA_MC_GONAPHONE_SERIE`),
  jamais fourni par le client ; aucune commande adb n'est construite avec une valeur venue du réseau ;
- aucun shell générique : seules des opérations nommées et bornées (capture d'écran, appui, glissement,
  trois touches système). Pas de texte saisi à distance : mot de passe, code et recherche restent dans la
  fenêtre native du Ryzen (limite volontaire, écrite dans l'interface) ;
- aucune observation ni journalisation du contenu : la capture part au propriétaire, n'est ni écrite ni
  journalisée, et n'est jamais mise en cache ;
- prise en main exclusive : une seule session (identifiant d'onglet) tient l'appareil ; toute autre est
  refusée (409) jusqu'à sa libération ou l'expiration (défaut 60 s sans requête) ;
- propriétaire seulement : le serveur refuse jeton de service, anonyme et autre compte (403/401) ;
  module absent hors périmètre personnel (404) ;
- aucune dépense, aucun changement de droits, aucune suppression : ce module ne lit et ne pilote que
  l'écran de l'émulateur dédié.
"""
import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path

SERIE_DEFAUT = 'emulator-5580'
ADB_DEFAUT = str(Path.home() / 'Android' / 'Sdk' / 'platform-tools' / 'adb')
TAILLE_MAX_CAPTURE = 8 * 1024 * 1024
DELAI_ADB = 12
PRISE_TTL_DEFAUT = 60
TOUCHES = {'retour': 4, 'accueil': 3, 'recentes': 187}
SESSION_RE = re.compile(r'[0-9a-f]{16,64}')


class GonaPhoneError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def _entier(v, bas, haut, quoi):
    if isinstance(v, bool) or not isinstance(v, int):
        raise GonaPhoneError(400, 'Coordonnée %s invalide' % quoi)
    if not bas <= v <= haut:
        raise GonaPhoneError(400, 'Coordonnée %s hors écran' % quoi)
    return v


def session_valide(v):
    """Identifiant d'onglet : 16 à 64 caractères hexadécimaux, rien d'autre."""
    t = v.strip().lower() if isinstance(v, str) else ''
    if not SESSION_RE.fullmatch(t):
        raise GonaPhoneError(400, 'Identifiant de session invalide')
    return t


def actif(env=None):
    """Le module n'existe que sur l'installation personnelle du Ryzen (variable explicite)."""
    e = os.environ if env is None else env
    return e.get('GONA_MC_GONAPHONE') == '1'


def proprietaire(user, env=None):
    """Comptes autorisés : le propriétaire habituel (défaut : thibaud). Jamais l'équipe."""
    e = os.environ if env is None else env
    liste = e.get('GONA_MC_GONAPHONE_OWNERS') or e.get('GONA_MC_CANDIDATURES_OWNERS') or 'thibaud'
    return user.strip().lower() in {x.strip().lower() for x in liste.split(',') if x.strip()}


def serie(env=None):
    e = os.environ if env is None else env
    s = (e.get('GONA_MC_GONAPHONE_SERIE') or SERIE_DEFAUT).strip()
    if not re.fullmatch(r'[A-Za-z0-9._-]{2,40}', s):
        raise GonaPhoneError(503, 'Numéro de série mal configuré')
    return s


def adb(env=None):
    e = os.environ if env is None else env
    return e.get('GONA_MC_ADB') or ADB_DEFAUT


class GonaPhone:
    """Pilotage borné de l'émulateur GONA Phone : capture d'écran, appui, glissement, touches, prise en main."""

    def __init__(self, data_dir, serial=None, adb_path=None, ttl=PRISE_TTL_DEFAUT, clock=time.time, runner=None):
        self.dossier = Path(data_dir) / 'gonaphone'
        self.fichier_prise = self.dossier / 'prise.json'
        self.serial = serial or SERIE_DEFAUT
        self.adb = adb_path or ADB_DEFAUT
        self.ttl = max(15, int(ttl))
        self.clock = clock
        self.runner = runner or self._lancer
        self.verrou = threading.Lock()
        self.taille_cache = None
        self.taille_ts = 0.0

    # -- adb borné ---------------------------------------------------------------------------------------
    def _lancer(self, args, binaire=False):
        """Exécute adb SANS shell, avec le numéro de série de la configuration en tête. Jamais d'argument venu du réseau."""
        argv = [self.adb, '-s', self.serial] + list(args)
        try:
            p = subprocess.run(argv, capture_output=True, timeout=DELAI_ADB, check=False)
        except FileNotFoundError:
            raise GonaPhoneError(503, 'adb est absent de cette installation')
        except subprocess.TimeoutExpired:
            raise GonaPhoneError(504, 'L’appareil ne répond pas (délai dépassé)')
        except OSError:
            raise GonaPhoneError(503, 'adb n’a pas pu démarrer')
        if p.returncode != 0:
            raise GonaPhoneError(502, 'Commande refusée par l’appareil')
        return p.stdout if binaire else p.stdout.decode('utf-8', 'replace')

    def etat(self):
        """État de l'appareil : présent/absent, taille d'écran connue, prise en main en cours."""
        info = {'serie': self.serial, 'pret': False, 'etat': 'absent', 'taille': self.taille_cache,
                'prise': None, 'ttl_s': self.ttl}
        try:
            brut = self.runner(['get-state']).strip()
        except GonaPhoneError as e:
            info['raison'] = e.message
            return info
        info['etat'] = brut or 'inconnu'
        info['pret'] = brut == 'device'
        if info['pret']:
            t = self._taille()
            info['taille'] = t
        else:
            info['raison'] = 'Appareil hors service (état %s)' % (brut or 'inconnu')
        p = self._prise()
        if p:
            info['prise'] = {'reste_s': max(0, int(p['ts'] + self.ttl - self.clock()))}
        return info

    def _taille(self):
        """Taille réelle de l'écran, rafraîchie au plus toutes les 2 minutes (sert à borner les appuis)."""
        if self.taille_cache and self.clock() - self.taille_ts < 120:
            return self.taille_cache
        try:
            brut = self.runner(['shell', 'wm', 'size'])
        except GonaPhoneError:
            return self.taille_cache
        m = re.search(r'(\d+)x(\d+)', brut or '')
        if m:
            self.taille_cache = {'l': int(m.group(1)), 'h': int(m.group(2))}
            self.taille_ts = self.clock()
        return self.taille_cache

    # -- prise en main exclusive -------------------------------------------------------------------------
    def _lire_prise(self):
        try:
            d = json.loads(self.fichier_prise.read_text('utf-8'))
        except (OSError, ValueError):
            return None
        if not isinstance(d, dict) or not isinstance(d.get('session'), str) or not isinstance(d.get('ts'), (int, float)):
            return None
        return d

    def _prise(self):
        """Prise valide (non expirée) ou None. Une prise expirée est effacée au passage."""
        d = self._lire_prise()
        if not d:
            return None
        if self.clock() - d['ts'] > self.ttl:
            try:
                self.fichier_prise.unlink()
            except OSError:
                pass
            return None
        return d

    def _ecrire_prise(self, session):
        self.dossier.mkdir(parents=True, exist_ok=True)
        tmp = self.fichier_prise.with_suffix('.tmp')
        tmp.write_text(json.dumps({'session': session, 'ts': self.clock()}), 'utf-8')
        os.replace(tmp, self.fichier_prise)

    def prendre(self, session, maintenant=False):
        """Accorde la prise en main à cette session, ou refuse (409) si une autre la tient."""
        s = session_valide(session)
        with self.verrou:
            d = self._prise()
            if d and d['session'] != s and not maintenant:
                reste = max(1, int(d['ts'] + self.ttl - self.clock()))
                raise GonaPhoneError(409, 'Prise en main par une autre session (encore %d s)' % reste)
            self._ecrire_prise(s)
            return {'prise': True, 'session': s, 'ttl_s': self.ttl}

    def liberer(self, session):
        """Libère la prise si elle appartient à cette session. Sans effet sinon (jamais la prise d'une autre)."""
        s = session_valide(session)
        with self.verrou:
            d = self._prise()
            if d and d['session'] == s:
                try:
                    self.fichier_prise.unlink()
                except OSError:
                    pass
                return {'prise': False, 'libere': True}
            return {'prise': bool(d), 'libere': False}

    def _exiger(self, session):
        """Renouvelle la prise si elle appartient à cette session ; refuse (409) sinon."""
        s = session_valide(session)
        with self.verrou:
            d = self._prise()
            if not d:
                self._ecrire_prise(s)      # l'écran libre se prend au premier regard (exclusif ensuite)
                return
            if d['session'] != s:
                reste = max(1, int(d['ts'] + self.ttl - self.clock()))
                raise GonaPhoneError(409, 'Prise en main par une autre session (encore %d s)' % reste)
            self._ecrire_prise(s)

    # -- opérations ---------------------------------------------------------------------------------------
    def ecran(self, session):
        """Capture PNG de l'écran de l'appareil, pour la session qui tient la prise en main. Jamais écrite sur disque."""
        self._exiger(session)
        data = self.runner(['exec-out', 'screencap', '-p'], binaire=True)
        if not isinstance(data, (bytes, bytearray)) or not data.startswith(b'\x89PNG\r\n\x1a\n'):
            raise GonaPhoneError(502, 'Capture illisible')
        if len(data) > TAILLE_MAX_CAPTURE:
            raise GonaPhoneError(502, 'Capture trop grosse')
        return bytes(data)

    def tactile(self, session, b):
        """Appui ou glissement borné à l'écran. Seuls tap et swipe existent."""
        self._exiger(session)
        if not isinstance(b, dict):
            raise GonaPhoneError(400, 'Requête invalide')
        t = self._taille()
        if not t:
            raise GonaPhoneError(503, 'Taille d’écran inconnue')
        op = b.get('action')
        if op == 'tap':
            x = _entier(b.get('x'), 0, t['l'] - 1, 'x')
            y = _entier(b.get('y'), 0, t['h'] - 1, 'y')
            self.runner(['shell', 'input', 'tap', str(x), str(y)])
            return {'ok': True, 'action': 'tap'}
        if op == 'swipe':
            x = _entier(b.get('x'), 0, t['l'] - 1, 'x')
            y = _entier(b.get('y'), 0, t['h'] - 1, 'y')
            x2 = _entier(b.get('x2'), 0, t['l'] - 1, 'x2')
            y2 = _entier(b.get('y2'), 0, t['h'] - 1, 'y2')
            duree = _entier(b.get('ms', 200), 50, 1500, 'ms')
            self.runner(['shell', 'input', 'swipe', str(x), str(y), str(x2), str(y2), str(duree)])
            return {'ok': True, 'action': 'swipe'}
        raise GonaPhoneError(400, 'Action tactile inconnue (tap ou swipe)')

    def touche(self, session, b):
        """Trois touches système seulement : retour, accueil, recentes. Aucun autre code clavier (pas de saisie à distance)."""
        self._exiger(session)
        if not isinstance(b, dict):
            raise GonaPhoneError(400, 'Requête invalide')
        nom = b.get('touche')
        if nom not in TOUCHES:
            raise GonaPhoneError(400, 'Touche inconnue (retour, accueil, recentes)')
        self.runner(['shell', 'input', 'keyevent', str(TOUCHES[nom])])
        return {'ok': True, 'touche': nom}
