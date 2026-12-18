"""BANC SORTIE AUDIO (appli Android ≥ v0.19) : mini serveur jetable, AUCUNE donnée réelle, AUCUN moteur.
Sert le vrai web/live.js, le vrai bloc #live-bar de index.html et des routes factices :
  /api/me (Live dispo) · /api/live/stt (texte fixe) · /api/chat (déclenche un tour) · /api/stream (SSE : phrases de test) · /api/live/tts (WAV fournis).
Usage : python3 sandbox_sortie.py PORT DOSSIER_WAV   (DOSSIER_WAV : e1.wav … e4.wav, voix Estelle réelle ou signaux de test)
Le micro de la page est factice (AndroidLiveMic simulé dans la page de banc) : window.__loud = true envoie de la parole, false du silence.
Le routage, le service d'appel et la lecture de la voix sont, eux, ceux de l'APK réel.
"""
import http.server, json, queue, re, sys, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PORT = int(sys.argv[1]); WAVS = Path(sys.argv[2])
SENTENCES = ["Bonjour Thibaud, j'ai regardé tes mails de ce matin.", "Le contrat Ingenao est signé, il reste l'IBAN du portail à renseigner avant vendredi.",
             "D'accord, je m'en occupe tout de suite.", "Trois créneaux d'une heure en visio sont proposés, le mardi, le mercredi et le jeudi après-midi."]
html = (ROOT / 'web/index.html').read_text(encoding='utf-8')
BAR = re.search(r'<div id="live-bar".*?</div>', html, re.S).group(0)
PAGE = """<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="/web/style.css"><link rel="stylesheet" href="/web/alpha.css"></head><body><div id="chat-status" class="status"></div>
<button id="livebtn" class="btn live-call" hidden>📞</button>""" + BAR + """
<script>
window.MC = { session: () => "banc-s1", refresh: () => Promise.resolve() };
window.__loud = false; window.__frames = 0;
// micro factice : 80 ms de PCM16 16 kHz poussés à la page (parole = bruit modulé fort, sinon quasi-silence)
window.AndroidLiveMic = { start() { if (window.__mic) return "ok:FAKE:noaec";
  window.__mic = setInterval(() => { const n = 1280, b = new Int16Array(n), a = window.__loud ? 9000 : 8;
    for (let i = 0; i < n; i++) b[i] = (Math.sin(i / 7) * 0.6 + (Math.random() - 0.5)) * a;
    let s = ""; const u = new Uint8Array(b.buffer); for (let i = 0; i < u.length; i++) s += String.fromCharCode(u[i]);
    window.__frames++; window.MCLiveMic && window.MCLiveMic.onPcm && window.MCLiveMic.onPcm(btoa(s)); }, 80); return "ok:FAKE:noaec"; },
  stop() { clearInterval(window.__mic); window.__mic = null; } };
// ?sim=1 : réponses route()/setEarpiece() SIMULÉES (téléphone avec écouteur, refus, Bluetooth) pour tester la logique de la page ; le reste de l'appli est réel.
if (location.search.includes("sim=1") && window.AndroidLiveCall) { const real = window.AndroidLiveCall, st = { mode: "speaker", refuse: false };
  const mk = () => JSON.stringify({ actif: true, mode: st.mode, ecouteur: true, native: st.mode === "speaker" || st.mode === "earpiece", volume: 30, raison: "" });
  window.__sim = st; window.__simCalls = [];
  const px = new Proxy(real, { get(t, k) { if (k === "route") return () => mk(); if (k === "setEarpiece") return b => { window.__simCalls.push(b); if (!st.refuse) st.mode = b ? "earpiece" : "speaker"; return mk(); }; const v = t[k]; return typeof v === "function" ? v.bind(t) : v; } });
  Object.defineProperty(window, "AndroidLiveCall", { get: () => px, set: () => {}, configurable: true }); }   // verrou : le WebView réinjecte l'objet réel après le chargement
</script><script src="/web/live.js"></script>
<script>if (location.search.includes("sim=1") && window.MCLive) { window.__simRoute = window.MCLive.route; window.MCLive.route = () => {}; }   // sim : les annonces du vrai service ne doivent pas écraser les réponses simulées
</script></body></html>"""
streams = []; lock = threading.Lock(); stats = {"tts": [], "chat": 0, "interrupt": 0}

def wav_for(text):
    for i, s in enumerate(SENTENCES):
        if text.strip().startswith(s[:18]): return (WAVS / f"e{i + 1}.wav").read_bytes()
    return (WAVS / "e1.wav").read_bytes()

def emit(ev):
    with lock:
        for q in streams: q.put(ev)

def tour():
    time.sleep(0.4)
    for s in SENTENCES[:3]:
        emit({"type": "delta", "text": s + " "}); time.sleep(0.25)
    emit({"type": "complete", "text": " ".join(SENTENCES[:3]), "status": "ok"})

class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, str): body = body.encode()
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body))); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/": return self._send(200, PAGE, "text/html; charset=utf-8")
        if p.startswith("/web/"):
            f = (ROOT / p[1:]).resolve()
            if ROOT in f.parents and f.is_file(): return self._send(200, f.read_bytes(), "text/css" if f.suffix == ".css" else "text/javascript; charset=utf-8")
            return self._send(404, "{}")
        if p == "/api/me": return self._send(200, json.dumps({"live": True}))
        if p == "/api/stats": return self._send(200, json.dumps(stats))
        if p == "/api/stream":
            self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.send_header("Cache-Control", "no-store"); self.send_header("Connection", "close"); self.end_headers()
            q = queue.Queue(); 
            with lock: streams.append(q)
            try:
                self.wfile.write(b"data: " + json.dumps({"type": "snapshot", "running": False}).encode() + b"\n\n"); self.wfile.flush()
                while True:
                    try: ev = q.get(timeout=15)
                    except queue.Empty: ev = {"type": "ping"}
                    self.wfile.write(b"data: " + json.dumps(ev).encode() + b"\n\n"); self.wfile.flush()
            except Exception: pass
            finally:
                with lock:
                    if q in streams: streams.remove(q)
            return
        self._send(404, "{}")
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0); body = self.rfile.read(n) if n else b""
        p = self.path.split("?")[0]
        if p == "/api/live/stt": return self._send(200, json.dumps({"text": "Dis-moi bonjour."}))
        if p == "/api/chat": stats["chat"] += 1; threading.Thread(target=tour, daemon=True).start(); return self._send(200, json.dumps({"ok": True, "session": "banc-s1"}))
        if p == "/api/live/tts":
            t = json.loads(body or b"{}").get("text", ""); stats["tts"].append(t[:30]); return self._send(200, wav_for(t), "audio/wav")
        if p == "/api/live/interrupt": stats["interrupt"] += 1; return self._send(200, "{}")
        return self._send(200, "{}")

http.server.ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
