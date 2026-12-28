"""Onglet « Navigateur » : porte d'entrée de Mission Control vers navigateur_service.py (socket Unix 0600).

Mission Control vérifie l'identité ; le service vérifie qui a la main. Deux rôles qui ne se mélangent jamais :
« humain » (session de Thibaud) et « agent » (jeton de service, GONA). Désactivé par défaut : GONA_MC_NAVIGATEUR=1."""
import http.client
import os
import socket

ACTIF = os.environ.get('GONA_MC_NAVIGATEUR', '') == '1'
SOCKET = os.environ.get('GONA_NAV_SOCKET', os.path.join(os.environ.get('XDG_RUNTIME_DIR', '/run/user/%d' % os.getuid()), 'gona-navigateur.sock'))
PROPRIETAIRES = {x.strip().lower() for x in os.environ.get('GONA_MC_NAVIGATEUR_OWNERS', os.environ.get('GONA_MC_CANDIDATURES_OWNERS', 'thibaud')).split(',') if x.strip()}
OPS = {'entree', 'vu', 'vue', 'aller', 'nav', 'onglet', 'dialogue', 'choisir', 'copier', 'demarrer', 'arreter', 'prendre', 'rendre', 'fichier_annuler', 'connexion', 'connexion_finie'}
CORPS_MAX = 1 << 20
FICHIER_MAX = 20 * 1024 * 1024


class _Connexion(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(SOCKET)


def appeler(role, op, corps, taille=None, entetes=None, delai=90):
    """Une requête vers le service → (statut, octets JSON). `corps` : octets, ou flux lu sur `taille`."""
    c = _Connexion('navigateur', timeout=delai)
    try:
        h = {'X-Role': role, 'Content-Length': str(len(corps) if taille is None else taille)}
        h.update(entetes or {})
        if taille is not None:
            def lire():
                reste = taille
                while reste > 0:
                    m = corps.read(min(65536, reste))
                    if not m:
                        return
                    reste -= len(m)
                    yield m
            c.request('POST', '/' + op, lire(), h)
        else:
            c.request('POST', '/' + op, corps, h)
        r = c.getresponse()
        return r.status, r.read()
    finally:
        c.close()


def flux():
    c = _Connexion('navigateur', timeout=40)
    try:
        c.request('GET', '/flux', headers={'X-Role': 'humain'})
        r = c.getresponse()
    except Exception:
        c.close()
        raise
    if r.status != 200:
        c.close()
        raise OSError('flux indisponible')
    return c, r
