"""Depuis le répertoire de sortie : python3 tests/e2e/prod01_video.py (websockets, ffmpeg)."""
import base64
import json
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

from websockets.sync.client import connect

URL = 'http://127.0.0.1:18786/'
AUDIO = """
(() => {
  const proto = AudioContext.prototype, original = proto.createAnalyser;
  proto.createAnalyser = function () {
    delete proto.createAnalyser;
    const node = original.call(this), capture = this.createScriptProcessor(4096, 1, 1);
    // Branche silencieuse en parallèle de la sortie normale, PCM mono sans Opus.
    const blocs = [];
    capture.onaudioprocess = e => blocs.push(e.inputBuffer.getChannelData(0).slice());
    window.frequenceSon = this.sampleRate;
    window.debutSon = performance.now();
    node.connect(capture);
    capture.connect(this.destination);
    window.couper = () => {
      node.disconnect(capture);
      capture.disconnect();
      capture.onaudioprocess = null;
      if (!blocs.length) throw Error('Capture PCM vide');
      window.son = new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onerror = () => reject(reader.error);
        reader.onload = () => resolve(reader.result.split(',')[1]);
        reader.readAsDataURL(new Blob(blocs));
      });
    };
    return node;
  };
  window.sceneDemo = villa.contentWindow.__sunset3d;
  window.ficheDemo = () => {
    const s = sceneDemo.etat();
    return !s.planAppel && s.selection === 'poste-1' && s.panneau === 'fiche';
  };
})();
"""


def filmer(ws, dossier):
    numero = 0

    def cdp(method, **params):
        nonlocal numero
        numero += 1
        ws.send(json.dumps(dict(id=numero, method=method, params=params)))
        while True:
            msg = json.loads(ws.recv(timeout=20))
            if msg.get('id') == numero:
                if 'error' in msg:
                    raise RuntimeError(msg['error'])
                return msg['result']

    def js(expression):
        r = cdp('Runtime.evaluate', expression=expression, userGesture=True,
                awaitPromise=True, returnByValue=True)
        if 'exceptionDetails' in r:
            raise RuntimeError(r['exceptionDetails'])
        return r['result'].get('value')

    images = []

    def filmer_jusqua(condition, limite=15, voix=None):
        fin = time.monotonic() + limite
        while time.monotonic() < fin:
            avant = js('performance.now()')
            jpeg = cdp('Page.captureScreenshot', format='jpeg', quality=89)['data']
            apres, ok, bouche = js(f'''[performance.now(), Boolean({condition}),
                sceneDemo.etat().planAppel ? sceneDemo.etat().voix.ouverture : null]''')
            fichier = dossier / f'{len(images):04}.jpg'
            fichier.write_bytes(base64.b64decode(jpeg))
            images.append(((avant + apres) / 2, fichier))
            if voix is not None and bouche is not None:
                voix.append((bouche, fichier))
            if ok:
                return
            time.sleep(max(0, .04 - (apres - avant) / 1000))
        raise RuntimeError(f"Attente dépassée pour {condition} — {js('texte.textContent')}")

    def plan(ms):
        filmer_jusqua(f'performance.now() >= {js("performance.now()") + ms}')

    cdp('Page.bringToFront')
    cdp('Emulation.setDeviceMetricsOverride', width=1100, height=720,
        deviceScaleFactor=1, mobile=False)
    cdp('Page.enable')
    cdp('Page.reload', ignoreCache=True)
    while json.loads(ws.recv(timeout=20)).get('method') != 'Page.loadEventFired':
        pass
    for _ in range(150):
        if js('document.querySelector("#villa")?.contentWindow.__sunset3d?.pret'):
            break
        time.sleep(.1)
    else:
        raise RuntimeError('Scène Sunset indisponible')
    js(AUDIO)
    plan(800)
    js("sceneDemo.selectionner('poste-1')")
    filmer_jusqua('ficheDemo()')
    plan(950)
    js('appeler.click()')
    filmer_jusqua('appel?.source && appel.pistes')
    # Interrompre vers 55 % de la phrase, au plus tard après 2,1 s.
    js("""setTimeout(() => {
        if (appel?.source?.buffer === appel.pistes[0]) pause.click();
    }, Math.min(2100, appel.pistes[0].duration * 550))""")
    for phrase in (1, 2):
        if phrase == 2:
            plan(850)
            js('pause.click()')
        mesures = []
        filmer_jusqua('appel?.interrompu' if phrase == 1 else 'pause.hidden', voix=mesures)
        ouvertures = [v for v, _ in mesures]
        if not ouvertures or max(ouvertures) - min(ouvertures) <= .05:
            raise RuntimeError(f'Phrase {phrase} — bouche immobile')
        apercu = max(mesures)[1]
        print(f'Phrase {phrase} — ouverture {min(ouvertures):.2f} à {max(ouvertures):.2f}')
    plan(450)
    js('couper(); fin.click()')
    filmer_jusqua('ficheDemo()')
    plan(1100)
    audio = dossier / 'son.f32le'
    audio.write_bytes(base64.b64decode(js('son'), validate=True))
    retard = round(js('debutSon') - images[0][0])
    liste = dossier / 'images.txt'
    with liste.open('w') as flux:
        for (t, fichier), (suite, _) in zip(images, images[1:]):
            flux.write(f"file '{fichier.name}'\nduration {(suite-t)/1000:.6f}\n")
        flux.write(f"file '{images[-1][1].name}'\n")
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'concat', '-i', liste,
                    '-f', 'f32le', '-ar', str(js('frequenceSon')), '-ac', '1', '-i', audio,
                    '-af', f'adelay={retard}:all=1,apad', '-shortest',
                    '-vf', 'fps=25', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
                    '-c:a', 'aac', '-movflags', '+faststart', 'Sunset.mp4'], check=True)
    Path('Apercu.jpg').write_bytes(apercu.read_bytes())


if __name__ == '__main__':
    with urlopen('http://127.0.0.1:19481/json/list', timeout=5) as reponse:
        cible = next((p for p in json.load(reponse)
                      if p['type'] == 'page' and p['url'] == URL), None)
    if not cible:
        raise SystemExit(f'Onglet absent — {URL}')
    with tempfile.TemporaryDirectory() as tmp, connect(
            cible['webSocketDebuggerUrl'], max_size=None) as ws:
        filmer(ws, Path(tmp))
