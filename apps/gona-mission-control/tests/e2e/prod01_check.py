"""Recette locale de preview_prod01.py sur Chrome déjà ouvert.

python3 tests/e2e/prod01_check.py [--format bureau|portrait|paysage]
JPEG dans le répertoire courant, bilan JSON sur stdout, code 1 si échec.
Nécessite websockets.sync.client. Aucun lancement de serveur ou de navigateur.
"""
import argparse
import base64
import json
import time
import urllib.request
from pathlib import Path


HOST = "127.0.0.1:19481"
PAGE = "http://127.0.0.1:18786/"
FORMATS = {"bureau": (1440, 900), "portrait": (390, 844), "paysage": (844, 390)}


def target():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f"http://{HOST}/json/list", timeout=10) as response:
        pages = json.load(response)
    for page in pages:
        if page["type"] == "page" and page["url"] == PAGE:
            return f"ws://{HOST}/devtools/page/{page['id']}"
    raise RuntimeError(f"Onglet introuvable pour {PAGE}")


class CDP:
    def __init__(self, socket):
        self.socket = socket
        self.seq = 0

    def call(self, method, **params):
        self.seq += 1
        self.socket.send(json.dumps(dict(id=self.seq, method=method, params=params)))
        deadline = time.monotonic() + 120
        while True:
            msg = json.loads(self.socket.recv(timeout=max(0, deadline - time.monotonic())))
            if msg.get("id") != self.seq:
                continue
            if "error" in msg:
                raise RuntimeError(f"{method} {msg['error']}")
            return msg["result"]

    def js(self, expression):
        reply = self.call("Runtime.evaluate", expression=expression, userGesture=True,
                          awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in reply:
            error = reply["exceptionDetails"]
            raise RuntimeError(error.get("exception", {}).get("description", error["text"]))
        return reply["result"].get("value")

    def reload(self, width, height):
        self.call("Emulation.setDeviceMetricsOverride", width=width, height=height,
                  deviceScaleFactor=1, mobile=False)
        origin = self.js("performance.timeOrigin")
        self.call("Page.reload", ignoreCache=True)
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            try:
                if self.js(f"""performance.timeOrigin !== {origin} &&
                    location.href === '{PAGE}' && document.readyState === 'complete' &&
                    innerWidth === {width} && innerHeight === {height} &&
                    !!document.querySelector('#villa')?.contentWindow.__sunset3d?.pret"""):
                    return
            except RuntimeError as error:
                if "context" not in str(error).lower():
                    raise
            time.sleep(.2)
        raise TimeoutError("Chargement de la villa ou initialisation WebGL")

    def shot(self, name):
        image = self.call("Page.captureScreenshot", format="jpeg", quality=92,
                          fromSurface=True, captureBeyondViewport=False)
        Path(name).write_bytes(base64.b64decode(image["data"], validate=True))
        return name


# Observer les rendus dans la page évite de perdre des mouvements entre deux
# échanges CDP. La sonde lit le morphing des lèvres après userData.animer.
SETUP = r"""
(async () => {
  const w = document.querySelector('#villa').contentWindow;
  const d = w.document, state = w.__sunset3d.etat;
  const button = id => document.getElementById(id);
  const sheet = d.getElementById('fiche');
  const s = state();
  if (s.monde !== 'demo' || !s.fictif || !s.directrice || !s.voixAnimee)
    throw Error('Démo 3D avec directrice animée requise');
  const wait = async (test, label) => {
    const start = performance.now();
    while (!test()) {
      const status = button('texte').textContent;
      if (/impossible|indisponible|Fin de la démo/i.test(status) ||
          performance.now() - start > 60000) throw Error(label + ' · ' + status);
      await new Promise(requestAnimationFrame);
    }
  };
  const context = () => {
    const {camera,cible,selection,panneau,refVue,suivi} = state();
    return {camera,cible,selection,panneau,refVue,suivi,focus:d.activeElement.id,
            scroll:sheet.scrollTop,scrollMax:sheet.scrollHeight-sheet.clientHeight};
  };
  const frame = s => JSON.stringify([s.camera,s.cible]);
  const stats = () => ({images:0, max:0, variations:0, dernier:0});
  const premiere = stats(), reprise = stats(), silence = stats();
  let phase = premiere, plan, secondZoom = false, stopTime, latency;
  const lips = w.__sunset3d.ouvertureLevres;
  let animation = w.requestAnimationFrame(observe);
  function observe() {
    animation = w.requestAnimationFrame(observe);
    const s = state();
    if (!s.voix.appel) return;
    const value = lips();
    if (plan && (!s.planAppel || s.approche || frame(s) !== plan)) secondZoom = true;
    if (phase === silence && latency === undefined) {
      if (s.voix.etat !== 'écoute') return;
      latency = performance.now() - stopTime;
    }
    phase.images++;
    phase.max = Math.max(phase.max,value);
    if (Math.abs(value-phase.dernier) > .001) phase.variations++;
    phase.dernier = value;
  }
  // Interrompre dès que le plan est stabilisé, sans attendre une capture
  // potentiellement plus longue que la phrase sous SwiftShader.
  function interrupt(e) {
    if (e.source !== window || e.data?.type !== 'sunset:voix' || phase !== premiere) return;
    const s = state();
    if (!s.planAppel || s.approche || premiere.variations < 2 ||
        !premiere.dernier || button('pause').hidden) return;
    plan = frame(s);
    phase = silence;
    stopTime = performance.now();
    button('pause').click();
  }
  w.addEventListener('message',interrupt);
  window.__prod01 = {
    async open() {
      d.getElementById('liste').click();
      d.querySelector('[data-poste="poste-1"]').click();
      await wait(() => !state().approche && state().panneau === 'fiche' &&
                 !sheet.hidden && Number.isFinite(lips()), 'Ouverture du dossier et repérage des lèvres');
      d.getElementById('fermer').focus({preventScroll:true});
      sheet.scrollTop = 120;
      const before = context();
      if (before.refVue !== 'démo/FICT-02' || before.suivi !== before.refVue ||
          before.focus !== 'fermer') throw Error('Dossier ou focus initial incorrect');
      return before;
    },
    async call() {
      button('appeler').click();
      await wait(() => latency !== undefined && button('pause').textContent === 'Reprendre',
                 'Parole puis interruption');
      const start = performance.now();
      await wait(() => performance.now()-start >= 500, 'Observation du silence');
      const s = state();
      return {premiere,silence,arret_ms:latency,camera:s.camera,cible:s.cible,
              enPause:s.planAppel && s.voix.etat === 'écoute' && !s.voix.ouverture &&
                      lips() === 0};
    },
    async resume() {
      phase = reprise;
      button('pause').click();
      await wait(() => reprise.max > 0, 'Reprise de la parole');
      return context();
    },
    async finish() {
      await wait(() => reprise.variations >= 2, 'Mouvement des lèvres à la reprise');
      const stable = state().planAppel && !secondZoom && frame(state()) === plan;
      button('fin').click();
      await wait(() => !state().voix.appel && !state().planAppel && !state().approche,
                 'Retour au dossier');
      await new Promise(requestAnimationFrame);
      return {reprise,sansDeuxiemeZoom:stable,apres:context()};
    },
    dispose() {
      w.removeEventListener('message',interrupt);
      w.cancelAnimationFrame(animation);
      if (!button('fin').hidden) button('fin').click();
      delete window.__prod01;
    }
  };
})()
"""


def check(cdp, name, large, result):
    result["dimensions"] = FORMATS[name]
    result["captures"] = []
    cdp.reload(*FORMATS[name])
    cdp.js(SETUP)
    try:
        if large:
            result["captures"].append(cdp.shot("large.jpg"))
        before = result["avant"] = cdp.js("__prod01.open()")
        call = result["appel"] = cdp.js("__prod01.call()")
        result["pendant"] = cdp.js("__prod01.resume()")
        result["captures"].append(cdp.shot(name + ".jpg"))
        result.update(cdp.js("__prod01.finish()"))
        after = result["apres"]
        result["defilementPossible"] = before["scrollMax"] > 0
        checks = {key: before[key] == after[key] for key in
                  ("camera", "cible", "focus", "selection", "panneau", "refVue", "suivi")}
        checks.update(
            scroll=(after["scroll"] == before["scroll"] and
                    (not result["defilementPossible"] or before["scroll"] > 0)),
            zoom=call["camera"] != before["camera"],
            bouche=call["premiere"]["variations"] >= 2,
            interruption=call["enPause"] and call["silence"]["max"] == 0,
            latence=call["arret_ms"] < 150,
            reprise=result["reprise"]["variations"] >= 2,
            sansDeuxiemeZoom=result["sansDeuxiemeZoom"],
        )
        result.update(controles=checks, ok=all(checks.values()))
    finally:
        cdp.js("window.__prod01?.dispose()")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--format", choices=FORMATS)
    selected = parser.parse_args().format
    results = {}
    report = {"ok": False, "formats": results}
    try:
        from websockets.sync.client import connect
        with connect(target(), max_size=None, open_timeout=10, close_timeout=5) as socket:
            cdp = CDP(socket)
            cdp.call("Page.bringToFront")
            try:
                for index, name in enumerate([selected] if selected else FORMATS):
                    result = results[name] = {}
                    try:
                        check(cdp, name, index == 0, result)
                    except Exception as error:
                        result.update(ok=False, erreur=f"{type(error).__name__} {error}")
            finally:
                cdp.call("Emulation.clearDeviceMetricsOverride")
        report["ok"] = all(item["ok"] for item in results.values())
    except Exception as error:
        report["erreur"] = f"{type(error).__name__} {error}"
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
