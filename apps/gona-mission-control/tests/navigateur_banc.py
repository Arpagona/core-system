"""Pages de test locales pour le navigateur partagé. Le résolveur d'essai n'existe qu'ici : le service en production
n'a aucun réglage qui ouvre une adresse interne."""
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import navigateur_filtre

FORMULAIRE = '''<!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Formulaire d’essai</title>
<style>body{font:18px sans-serif;margin:24px;background:#fff;min-height:2400px}label{display:block;margin:14px 0 4px}input,select{font:inherit;padding:8px;width:min(320px,90%)}
#carre{width:120px;height:80px;background:#e33;margin:16px 0}</style><h1>Formulaire d’essai</h1>
<label for="nom">Nom</label><input id="nom" name="nom"><label for="mdp">Mot de passe</label><input id="mdp" type="password">
<label for="pays">Pays</label><select id="pays"><option>Belgique</option><option>France</option></select>
<label for="ville">Ville</label><input id="ville"><p><button id="ok" type="button">Valider</button> <span id="res"></span></p><div id="carre"></div>
<input id="doc" type="file" aria-label="Document"><button id="voir" type="button">Voir</button><button id="alerte" type="button">Alerte</button><a id="pop" href="/simple" target="_blank">Nouvelle page</a>
<script>carre.onmousedown=()=>{carre.style.background=carre.style.background==="rgb(34, 34, 238)"?"#e33":"#22e"};
ok.onclick=()=>{res.textContent="Merci "+nom.value+" de "+ville.value+", "+pays.value+", secret de "+mdp.value.length+" signes"};
voir.onclick=()=>{mdp.type="text"};alerte.onclick=()=>{alert("Bonjour")};doc.onchange=()=>{res.textContent="fichier "+doc.files[0].name+" "+doc.files[0].size};</script>'''


class Page(BaseHTTPRequestHandler):
    vus = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        Page.vus.append((self.headers.get('Host'), self.path))
        if self.path.startswith('/vers?'):
            self.send_response(302); self.send_header('Location', self.path[6:]); self.end_headers(); return
        corps = {'/': FORMULAIRE, '/simple': '<title>Simple</title><p>Page simple', '/cookie': '<title>c</title>' + (self.headers.get('Cookie') or 'aucun'),
                 '/fuite': '<title>fuite</title><p id=r>attente<script>Promise.all(["http://127.0.0.1:%d/interne","http://localhost:%d/interne","http://192.168.68.1/","http://[::1]:%d/interne"].map(u=>fetch(u,{mode:"no-cors"}).then(x=>x.type,()=>"echec"))).then(l=>{let p=new RTCPeerConnection({iceServers:[]}),n=0;p.createDataChannel("x");p.onicecandidate=e=>{if(e.candidate&&e.candidate.candidate)n++};p.createOffer().then(o=>p.setLocalDescription(o));setTimeout(()=>{r.textContent="fini "+l.join(",")+" ice="+n},1500)})</script>' % ((self.server.server_port,) * 3),
                 }.get(self.path, 'autre').encode()
        self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8')
        if self.path == '/':
            self.send_header('Set-Cookie', 'session=abc')
        self.send_header('Content-Length', str(len(corps))); self.end_headers(); self.wfile.write(corps)


def demarrer():
    s = ThreadingHTTPServer(('127.0.0.1', 0), Page); s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()

    def resolveur(hote, port):
        if hote == 'essai.test':
            return [('127.0.0.1', s.server_port)]
        return navigateur_filtre.resoudre(hote, port)
    return s, resolveur
