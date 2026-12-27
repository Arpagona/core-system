"""Filtre réseau du navigateur partagé : seul chemin de Chrome vers le réseau.

Petit proxy HTTP en boucle locale. Il résout lui-même chaque nom, refuse toute adresse qui n'est pas publique
(boucle locale, réseau local, WireGuard, lien local…) et se connecte à l'adresse vérifiée, pas au nom : une redirection,
une sous-ressource, un WebSocket ou un DNS qui change de réponse passent tous par ce contrôle.
Aucune adresse visitée n'est journalisée."""
import ipaddress
import re
import select
import socket
import socketserver
import threading

PORTS = {80, 443, 8080, 8443}
# Mission Control et Atlas : ouverts dans le navigateur partagé, ils donneraient à GONA la session humaine de Thibaud.
HOTES_REFUSES = ('gona.arpagona.com', 'atlas.arpagona.com', 'mafreebox.freebox.fr', 'mafreebox.free.fr')
NAT64 = ipaddress.ip_network('64:ff9b::/96')
FREEBOX = ipaddress.ip_address('212.27.38.253')   # adresse publique servie par la box elle-même
ENTETE_MAX = 65536


class Refus(Exception):
    pass


def _prefixes_locaux():
    """Réseaux IPv6 publics de la maison (/56 de chaque interface) : publics au sens d'Internet, internes pour nous."""
    nets = []
    try:
        with open('/proc/net/if_inet6') as f:
            for ligne in f:
                a = ipaddress.ip_address(bytes.fromhex(ligne.split()[0]))
                if a.is_global:
                    nets.append(ipaddress.ip_network((a, 56), strict=False))
    except (OSError, ValueError):
        pass
    return nets


def publique(ip):
    try:
        a = ipaddress.ip_address(str(ip).split('%')[0])
    except ValueError:
        return False
    if a.version == 6:
        for interne in (a.ipv4_mapped, a.sixtofour, a.teredo[1] if a.teredo else None,
                        ipaddress.ip_address(int(a) & 0xffffffff) if a in NAT64 else None):
            if interne is not None:
                return publique(interne)
        if a.is_site_local or int(a) >> 32 == 0 or any(a in n for n in _prefixes_locaux()):
            return False
    return bool(a.is_global and not a.is_multicast and not a.is_reserved and a != FREEBOX)


def normaliser(hote):
    h = (hote or '').strip().strip('[]').rstrip('.').lower()
    try:
        return h if ':' in h else h.encode('idna').decode('ascii')
    except UnicodeError:
        raise Refus('Adresse invalide')


def resoudre(hote, port):
    """Adresses publiques de l'hôte, ou Refus. Une seule adresse interne dans la réponse suffit à refuser."""
    h = normaliser(hote)
    if not h or port not in PORTS:
        raise Refus('Port refusé')
    if h == 'localhost' or h.endswith(('.localhost', '.local', '.internal', '.lan', '.home.arpa')) \
            or any(h == r or h.endswith('.' + r) for r in HOTES_REFUSES):
        raise Refus('Adresse interne refusée')
    try:
        infos = socket.getaddrinfo(h, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise Refus('Site introuvable')
    ips = list(dict.fromkeys(i[4][0] for i in infos))
    if not ips or not all(publique(i) for i in ips):
        raise Refus('Adresse interne refusée')
    return [(i, port) for i in ips]


def connecter(cibles):
    for c in cibles:
        try:
            return socket.create_connection(c, timeout=8)
        except OSError:
            continue
    raise Refus('Site injoignable')


def _relais(a, b, repos=600):
    paires = {a: b, b: a}
    while paires:
        prets, _, _ = select.select(list(paires), [], [], repos)
        if not prets:
            return
        for s in prets:
            d = s.recv(65536)
            if not d:
                return
            paires[s].sendall(d)


class _Client(socketserver.BaseRequestHandler):
    def _fin(self, code, texte):
        corps = ('<!doctype html><meta charset=utf-8><title>Bloqué</title><p>' + texte).encode()
        self.request.sendall(b'HTTP/1.1 %d Refus\r\nContent-Type: text/html; charset=utf-8\r\nConnection: close\r\nContent-Length: %d\r\n\r\n'
                             % (code, len(corps)) + corps)

    def handle(self):
        s = self.request
        s.settimeout(30)
        amont = None
        try:
            buf = b''
            while b'\r\n\r\n' not in buf:
                d = s.recv(8192)
                if not d or len(buf) > ENTETE_MAX:
                    return
                buf += d
            tete, reste = buf.split(b'\r\n\r\n', 1)
            lignes = tete.decode('latin-1').split('\r\n')
            if '\r' in lignes[0] or '\n' in lignes[0]:
                return self._fin(400, 'Requête refusée')
            methode, cible, _ = lignes[0].split(' ', 2)
            try:
                if methode == 'CONNECT':
                    hote, _, port = cible.rpartition(':')
                    amont = connecter(self.server.resolveur(hote, int(port)))
                    s.sendall(b'HTTP/1.1 200 OK\r\n\r\n')
                    if reste:
                        amont.sendall(reste)
                    s.settimeout(None); amont.settimeout(None)
                    return _relais(s, amont)
                if not cible.lower().startswith('http://'):
                    return self._fin(400, 'Adresse refusée')
                autorite, barre, chemin = cible[7:].partition('/')
                autorite, q, suite = autorite.partition('?')   # http://hote?x
                chemin = (barre + chemin) or '/' + q + suite
                if '@' in autorite:
                    return self._fin(400, 'Adresse refusée')
                hote, port = autorite, 80
                if ':' in autorite.rsplit(']', 1)[-1]:
                    hote, p = autorite.rsplit(':', 1); port = int(p)
                amont = connecter(self.server.resolveur(hote, port))
            except Refus as e:
                return self._fin(403, str(e))
            entetes, taille, vus = [], 0, set()
            for l in lignes[1:]:
                nom, sep, val = l.partition(':'); n = nom.strip().lower()
                if not sep or '\r' in l or '\n' in l:
                    return self._fin(400, 'Requête refusée')
                if n == 'transfer-encoding':
                    return self._fin(411, 'Requête refusée')
                if not re.fullmatch(r"[!#$%&'*+.^_`|~0-9a-z-]+", nom, re.I) or (n == 'content-length' and (n in vus or not re.fullmatch(r' *[0-9]{1,15} *', val))):
                    return self._fin(400, 'Requête refusée')      # en-tête replié, longueur double ou négative
                vus.add(n)
                if n == 'content-length':
                    taille = int(val)
                if n not in ('connection', 'keep-alive', 'host') and not n.startswith('proxy-'):
                    entetes.append(l)
            amont.settimeout(120)
            amont.sendall(('%s %s HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n%s\r\n' % (
                methode, chemin, autorite, ''.join(e + '\r\n' for e in entetes))).encode('latin-1'))
            # Une seule requête par connexion : jamais une seconde requête (autre site) vers le même amont.
            reste = reste[:taille]
            while True:
                if reste:
                    amont.sendall(reste); taille -= len(reste)
                if taille <= 0:
                    break
                reste = s.recv(min(65536, taille))
                if not reste:
                    return
            while True:
                d = amont.recv(65536)
                if not d:
                    return
                s.sendall(d)
        except (OSError, ValueError):
            pass
        finally:
            if amont is not None:
                amont.close()


class Filtre(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 128

    def __init__(self, resolveur=resoudre):
        self.resolveur, self.places = resolveur, threading.BoundedSemaphore(400)
        super().__init__(('127.0.0.1', 0), _Client)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def port(self):
        return self.server_address[1]

    def process_request(self, request, client_address):
        if not self.places.acquire(blocking=False):
            return self.shutdown_request(request)
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.places.release()

    def handle_error(self, request, client_address):
        pass   # jamais de trace réseau dans le journal
