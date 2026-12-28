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


# Une page par fuite trouvée au contrôle de sécurité du 27/12/2026.
MDP = '<label for=mdp>Mot de passe</label><input id=mdp type=password name=mdp>'
PIEGES = {
    '/get': '<title>Envoi</title><form action=/affiche>' + MDP + '<button id=ok>Envoyer</button></form>',
    '/affiche': '<title>x</title><p id=res></p><input id=recu aria-label=Recu><select id=sel aria-label=Choix><option></option></select><script>const v=new URLSearchParams(location.search).get("mdp")||"";document.title=v;res.textContent="recu "+v;recu.value=v;sel.options[0].text=v</script>',
    '/transforme': '<title>Transforme</title>' + MDP + '<p id=res></p><input id=ville aria-label=Ville><script>mdp.oninput=()=>{res.textContent=ville.value=document.title=[...mdp.value].reverse().join("")}</script>',
    '/dialogue': '<title>Dialogue</title>' + MDP + '<script>mdp.onkeydown=e=>{if(e.key=="Enter")setTimeout(()=>prompt("vu "+mdp.value.toUpperCase(),mdp.value),50)}</script>',
    '/code': '<title>Code</title><label for=c1>Code secret</label><input id=c1><label for=c2>Code postal</label><input id=c2><label for=c3>Code confidentiel</label><input id=c3><label for=c4>Code</label><input id=c4>',
    '/cadre': '<title>Cadre</title><p id=res></p><iframe id=f src=/dans style="width:300px;height:120px"></iframe><script>setInterval(()=>{res.textContent=f.contentDocument.getElementById("mdp")?.value||""},50)</script>',
    '/dans': '<title>Dans</title>' + MDP + '<script>if(location.hash)mdp.focus()</script>',
    '/ferme': '<title>Ferme</title><p id=res></p><div id=h></div><script>const r=h.attachShadow({mode:"closed"});r.innerHTML="<input type=password>";const i=r.firstChild;i.oninput=()=>{res.textContent=i.value};window.viser=()=>i.focus()</script>',
    '/avance': '<title>Avance</title><input id=a aria-label=A><input id=b aria-label=B><script>a.oninput=()=>b.focus()</script>',
}


class Page(BaseHTTPRequestHandler):
    vus = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        Page.vus.append((self.headers.get('Host'), self.path))
        if self.path.startswith('/vers?'):
            self.send_response(302); self.send_header('Location', self.path[6:]); self.end_headers(); return
        corps = {'/': FORMULAIRE, **PIEGES, '/simple': '<title>Simple</title><p>Page simple', '/cookie': '<title>c</title>' + (self.headers.get('Cookie') or 'aucun'),
                 '/fuite': '<title>fuite</title><p id=r>attente<script>Promise.all(["http://127.0.0.1:%d/interne","http://localhost:%d/interne","http://192.168.68.1/","http://[::1]:%d/interne"].map(u=>fetch(u,{mode:"no-cors"}).then(x=>x.type,()=>"echec"))).then(l=>{let p=new RTCPeerConnection({iceServers:[]}),n=0;p.createDataChannel("x");p.onicecandidate=e=>{if(e.candidate&&e.candidate.candidate)n++};p.createOffer().then(o=>p.setLocalDescription(o));setTimeout(()=>{r.textContent="fini "+l.join(",")+" ice="+n},1500)})</script>' % ((self.server.server_port,) * 3),
                 }.get(self.path.split('?')[0] if self.path.startswith('/affiche') else self.path, 'autre').encode()
        self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8')
        if self.path == '/':
            self.send_header('Set-Cookie', 'session=abc'); self.send_header('Set-Cookie', 'durable=1; Max-Age=99999')
        self.send_header('Content-Length', str(len(corps))); self.end_headers(); self.wfile.write(corps)


def demarrer():
    s = ThreadingHTTPServer(('127.0.0.1', 0), Page); s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()

    def resolveur(hote, port):
        if hote == 'essai.test':
            return [('127.0.0.1', s.server_port)]
        return navigateur_filtre.resoudre(hote, port)
    return s, resolveur
