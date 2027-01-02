"""Prévisualisation SUNSET-PROD-01, sans profil Mission Control.

Depuis le dossier contenant p1.wav et p2.wav, lancer ce fichier avec Python 3
puis ouvrir http://127.0.0.1:18786/. Ajouter ?cine=1 pour simuler une consultation de 3 s.
Avec --test, aucun port n'est ouvert.
"""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from atelier_sunset3d import demo, demo_agents  # noqa: E402

ADDRESS = ('127.0.0.1', 18786)
HOSTS = ('127.0.0.1:18786', 'localhost:18786')
SCENE = '/atelier?vue=sunset3d&monde=demo'
API = {
    '/api/atelier/sunset3d/demo': demo,
    '/api/atelier/sunset3d/agents?monde=demo': demo_agents,
}
WEB = ROOT / 'web'
FILES = {
    SCENE: (WEB / 'sunset3d.html', 'text/html; charset=utf-8'),
    '/sunset3d.css': (WEB / 'sunset3d.css', 'text/css; charset=utf-8'),
    **{'/' + name: (WEB / name, 'text/javascript; charset=utf-8') for name in (
        'sunset3d.js', 'sunset3d-panorama.js', 'sunset-directrice.js',
        'sunset-tv.js', 'atelier_terminal.js', 'vendor/three.module.min.js',
    )},
    '/p1.wav': (Path.cwd() / 'p1.wav', 'audio/wav'),
    '/p2.wav': (Path.cwd() / 'p2.wav', 'audio/wav'),
}

PAGE = """<!doctype html>
<html lang="fr">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Sunset · Démo scénarisée</title>
<style>
* { box-sizing:border-box }
body { margin:0; height:100vh; height:100dvh; display:grid; grid-template-rows:minmax(0,1fr) auto;
  background:#1f0a14; color:#fff5e8; font:14px/1.35 system-ui,sans-serif }
iframe { width:100%; height:100%; border:0 }
footer { display:flex; gap:1rem; align-items:center; border-top:1px solid #ffffff24;
  padding:7px max(3vw,env(safe-area-inset-right)) max(7px,env(safe-area-inset-bottom)) max(3vw,env(safe-area-inset-left)) }
small { color:#efc8bc; display:block; font-size:12px }
strong { color:#ffd29b }
#texte { flex:1; text-align:center; text-wrap:balance; align-content:center; min-height:2.7em }
#texte:empty { display:none }
nav { display:flex; gap:7px; margin-left:auto }
button { min-height:42px; padding:0 14px; border:1px solid #ffffff40; border-radius:12px;
  font:inherit; font-weight:650; color:inherit; background:#ffffff0e; cursor:pointer;
  transition:transform .12s, background-color .15s }
#appeler { background:#ffbe83; color:#280a19; border-color:transparent }
#fin { color:#ffb5c6 }
button:hover { background:#ffffff22 }
button:focus-visible { outline:3px solid #4cd7f6; outline-offset:2px }
button:active { transform:scale(.97) }
@media (max-width:760px) {
  footer { flex-wrap:wrap; gap:5px 8px; font-size:13px }
  #texte { order:1; flex-basis:100% }
  button { padding:0 10px }
}
@media (max-width:430px) {
  footer:has(#fin:not([hidden])) { justify-content:center }
  footer:has(#fin:not([hidden])) small { display:inline; margin-left:6px }
  nav:has(#fin:not([hidden])) { margin:0 }
}
@media (prefers-reduced-motion:reduce) {
  button { transition:none }
  button:active { transform:none }
}
</style>
<body>
<iframe id="villa" title="Atelier Sunset en 3D" src="/atelier?vue=sunset3d&amp;monde=demo"></iframe>
<footer>
  <div><strong>Démo scénarisée</strong><small>Sans micro ni envoi</small></div>
  <div id="texte" role="status"></div>
  <nav aria-label="Appel de démonstration">
    <button id="appeler">Écouter Estelle</button>
    <button id="pause" hidden>Interrompre</button>
    <button id="fin" hidden>Raccrocher</button>
  </nav>
</footer>
<script>
'use strict';
const villa = document.getElementById('villa');
const texte = document.getElementById('texte');
const appeler = document.getElementById('appeler');
const pause = document.getElementById('pause');
const fin = document.getElementById('fin');
const phrases = [
  'Deux devis attendent ta réponse. Celui de lundi est prioritaire.',
  'Pour lundi, je te propose une relance. Rien ne part sans ton accord.'
];
const cine = location.search === '?cine=1';
let appel = null, seq = 0, tour = 0;

function voix(etat, ouverture = 0, consultation = false) {
  villa.contentWindow.postMessage({
    type:'sunset:voix', appel:!!appel, ouverture, etat, consultation, tour, seq:++seq
  }, location.origin);
}

function arreterLecture() {
  clearTimeout(appel.minuteur);
  cancelAnimationFrame(appel.image);
  if (appel.source) {
    appel.source.onended = null;
    appel.source.stop();
    appel.source.disconnect();
    appel.source = null;
  }
}

function raccrocher(message = '') {
  if (!appel) return;
  arreterLecture();
  appel.audio.close();
  appel = null;
  voix('écoute');
  texte.textContent = message;
  appeler.hidden = false;
  fin.hidden = pause.hidden = true;
}

function lire(index) {
  const session = appel;
  const {audio, analyseur, signal, pistes} = session;
  const source = audio.createBufferSource();
  appel.source = source;
  source.buffer = pistes[index];
  source.connect(analyseur);
  texte.textContent = phrases[index];
  pause.textContent = 'Interrompre';
  pause.hidden = false;

  function mesurer() {
    if (appel?.source !== source) return;
    analyseur.getFloatTimeDomainData(signal);
    let energie = 0;
    for (const valeur of signal) energie += valeur * valeur;
    const rms = Math.sqrt(energie / signal.length);
    // Même seuil de silence et même gain que la sortie de live.js.
    const ouverture = Math.min(1, Math.max(0, (rms - .006) * 6));
    voix(ouverture ? 'parole' : 'reflexion', ouverture);
    appel.image = requestAnimationFrame(mesurer);
  }
  source.onended = () => {
    if (appel?.source !== source) return;
    cancelAnimationFrame(appel.image);
    source.disconnect();
    appel.source = null;
    if (index === 0) {
      voix('reflexion', 0, cine);
      texte.textContent = cine ? 'Simulation · Consultation Hermès fictive (3 s)' : 'Estelle réfléchit…';
      appel.minuteur = setTimeout(() => {
        if (appel === session && !session.interrompu && !session.source) lire(1);
      }, cine ? 3000 : 1400);
    } else {
      voix('écoute');
      texte.textContent = 'Estelle écoute · Fin de la démo';
      pause.hidden = true;
    }
  };
  source.start();
  mesurer();
}

async function charger(audio, url) {
  const reponse = await fetch(url, {credentials:'omit'});
  if (!reponse.ok) throw Error();
  return audio.decodeAudioData(await reponse.arrayBuffer());
}

async function demarrer() {
  if (appel) return;
  let session;
  try {
    const audio = new AudioContext();
    session = appel = {audio};
    tour++;
    appeler.hidden = true;
    fin.hidden = false;
    texte.textContent = 'Estelle écoute…';
    voix('écoute');
    const analyseur = audio.createAnalyser();
    analyseur.fftSize = 1024;
    analyseur.connect(audio.destination);
    session.analyseur = analyseur;
    session.signal = new Float32Array(analyseur.fftSize);
    // Déverrouiller la sortie pendant le geste, avant tout chargement asynchrone.
    const [, premiere, seconde] = await Promise.all([
      audio.resume(), charger(audio, '/p1.wav'), charger(audio, '/p2.wav')
    ]);
    if (appel !== session) return;
    session.pistes = [premiere, seconde];
    lire(0);
  } catch {
    if (session && appel === session) raccrocher('Lecture impossible · Vérifiez p1.wav et p2.wav.');
    else if (!session) texte.textContent = 'Web Audio indisponible.';
  }
}

pause.onclick = () => {
  if (!appel?.pistes) return;
  if (appel.interrompu) {
    appel.interrompu = false;
    lire(1);
  } else {
    arreterLecture();
    appel.interrompu = true;
    tour++;
    voix('écoute');
    texte.textContent = 'Estelle écoute…';
    pause.textContent = 'Reprendre';
  }
};
appeler.onclick = demarrer;
fin.onclick = () => raccrocher();
window.addEventListener('pagehide', () => raccrocher());
window.addEventListener('message', event => {
  if (event.origin === location.origin && event.source === villa.contentWindow &&
      event.data?.type === 'sunset:appeler') demarrer();
});
</script>
</body>
</html>"""


class Preview(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_error(self, code, message=None, explain=None):
        self.send_response(code)
        self.send_header('Content-Length', '0')
        self.end_headers()

    def do_GET(self):
        hosts = self.headers.get_all('Host', [])
        if len(hosts) != 1 or hosts[0] not in HOSTS:
            return self.send_error(403)
        # BaseHTTPRequestHandler normalise les doubles barres initiales.
        if self.requestline.split()[1] != self.path:
            return self.send_error(404)
        if self.path in ('/', '/?cine=1'):
            body, mime = PAGE.encode(), 'text/html; charset=utf-8'
        elif self.path in API:
            body, mime = json.dumps(API[self.path]()).encode(), 'application/json'
        elif self.path in FILES:
            path, mime = FILES[self.path]
            try:
                if path.resolve() != path or not path.is_file():
                    return self.send_error(404)
                body = path.read_bytes()
            except OSError:
                return self.send_error(404)
        else:
            return self.send_error(404)

        self.send_response(200)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Permissions-Policy', 'microphone=(), camera=()')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        scripts = "'unsafe-inline'" if self.path in ('/', '/?cine=1') else "'self'"
        self.send_header('Content-Security-Policy',
                         f"default-src 'self'; script-src {scripts}; style-src 'self' 'unsafe-inline'; "
                         "frame-ancestors 'self'; base-uri 'none'; form-action 'none'; object-src 'none'")
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    do_HEAD = do_GET


class LocalServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        # Une fermeture de l'onglet pendant un transfert ne doit rien journaliser.
        pass


def tests():
    """Exercer le vrai gestionnaire HTTP sur deux flux en mémoire."""
    import io
    import unittest
    from unittest.mock import patch

    class Requete(Preview):
        def setup(self):
            self.rfile, self.wfile = self.request

        def finish(self):
            pass

    class Contrat(unittest.TestCase):
        def requete(self, cible, code=200, host=HOSTS[0], methode='GET'):
            flux = io.BytesIO()
            brut = f'{methode} {cible} HTTP/1.1\r\nHost: {host}\r\n\r\n'
            Requete((io.BytesIO(brut.encode()), flux), ADDRESS, None)
            entete, corps = flux.getvalue().split(b'\r\n\r\n', 1)
            self.assertEqual(int(entete.split()[1]), code, cible)
            return corps

        def test_demo(self):
            self.assertEqual(self.requete('/?cine=1'), self.requete('/'))
            self.requete('/?cine=1&monde=reel', 404)
            self.assertIn(SCENE.replace('&', '&amp;').encode(), self.requete('/'))
            for route, (path, mime) in FILES.items():
                if mime != 'audio/wav':
                    self.assertEqual(self.requete(route), path.read_bytes())
            for route, produire in API.items():
                donnees = json.loads(self.requete(route))
                self.assertEqual(donnees, produire())
                self.assertTrue(donnees['fictif'])

        def test_audio(self):
            with patch.object(Path, 'is_file', return_value=True), \
                    patch.object(Path, 'read_bytes', return_value=b'RIFF') as lire:
                for url in ('/p1.wav', '/p2.wav'):
                    self.assertEqual(self.requete(url), b'RIFF')
                lire.side_effect = FileNotFoundError
                self.requete('/p1.wav', 404)

        def test_refus(self):
            for host in ('externe.invalid', HOSTS[0] + '\r\nHost: externe.invalid', ''):
                self.requete('/', 403, host=host)
            for cible in ('/atelier', SCENE.replace('demo', 'reel'), SCENE + '&monde=reel',
                          '/api/atelier/sunset3d/agents', '/api/atelier/sunset3d/reel',
                          '/api/atelier/terminal', '/app.js', '/server.py', '/../server.py',
                          '//sunset3d.js', '/p3.wav'):
                self.requete(cible, 404)
            self.requete('/', 501, methode='POST')

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Contrat)
    return unittest.TextTestRunner().run(suite).wasSuccessful()


if __name__ == '__main__':
    if sys.argv[1:] == ['--test']:
        raise SystemExit(not tests())
    if sys.argv[1:]:
        raise SystemExit('Usage: preview_prod01.py [--test]')
    with LocalServer(ADDRESS, Preview) as serveur:
        try:
            serveur.serve_forever()
        except KeyboardInterrupt:
            pass
