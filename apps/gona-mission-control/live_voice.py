"""Mode vocal Live — côté serveur : STT (faster-whisper) et TTS (Piper) locaux, modèles gardés chauds.

Un seul processus `live_worker.py` (interpréteur Hermes qui possède faster-whisper et Piper), lancé à la demande,
arrêté après une période sans appel pour rendre la mémoire. 0 € : aucun service distant. Coupure : GONA_MC_LIVE=0.
"""
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKER = HERE / 'live_worker.py'
VOICE_PY = os.environ.get('MC_VOICE_PYTHON', sys.executable)
IDLE_S = int(os.environ.get('GONA_MC_LIVE_IDLE_S', '900'))
MAX_WAV = 3_000_000   # ~90 s de 16 kHz mono 16 bits
MAX_TEXT = 1200

# Consigne ajoutée aux tours vocaux : l'agent garde ses outils et sa mémoire, seul le style change.
# Raisonnement léger par défaut pour un tour vocal (latence) ; un réglage /reasoning explicite de l'utilisateur prime.
REASONING = os.environ.get('LIVE_REASONING', 'low')
# Modèle plus rapide pour le vocal (vide = modèle du profil) ; un /model explicite prime.
MODEL = os.environ.get('LIVE_MODEL', '')
INSTRUCTIONS = ("[Mode vocal Live] Tu parles à Thibaud à voix haute, en direct. Réponds comme à l'oral : une à trois phrases courtes, "
                "naturelles, sans markdown, sans liste, sans lien, sans emoji, nombres et unités dits en toutes lettres quand c'est plus clair. "
                "Va droit au but ; si une recherche ou un outil est nécessaire, annonce-le en quelques mots puis fais-le. "
                "Pour un contenu long ou technique, dis l'essentiel et écris le détail dans un fichier ou le fil texte, en le signalant.")


TARGETED_MEMORY = (
    "[GONA Live — rappel ciblé v1]\n"
    "Pour un échange courant ou une question déjà résolue par le contexte, n'appelle pas Hindsight. "
    "Si ta réponse dépend d'une décision ancienne, d'une correction, d'un engagement ou d'un fait "
    "personnel absent du contexte, appelle hindsight_recall avec une requête ciblée et attends le résultat "
    "avant d'avancer une réponse de fond. N'attends pas le prochain tour. Une correction explicite récente "
    "dans le fil prime sur un souvenir ancien, et ne déclenche pas de recherche à elle seule. "
    "Si le résultat manque, est ambigu ou contredit la source actuelle, indique ce que tu ne peux pas confirmer."
)


def enabled():
    return os.environ.get('GONA_MC_LIVE', '1') != '0' and WORKER.is_file()


def valid_wav(b):
    """WAV PCM 16 bits, mono, 16 kHz, taille bornée (en-tête RIFF vérifié avant d'envoyer au modèle)."""
    if not (isinstance(b, (bytes, bytearray)) and 44 < len(b) <= MAX_WAV and b[:4] == b'RIFF' and b[8:12] == b'WAVE'):
        return False
    ch, rate, bits = int.from_bytes(b[22:24], 'little'), int.from_bytes(b[24:28], 'little'), int.from_bytes(b[34:36], 'little')
    return ch == 1 and rate == 16000 and bits == 16


def speakable(text):
    """Texte prononçable : sans markdown, code, liens, emoji ni références de fichiers joints."""
    t = re.sub(r'```.*?```', ' ', text or '', flags=re.S)
    t = re.sub(r'MEDIA:\S+', ' ', t)
    t = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', t)
    t = re.sub(r'https?://\S+', ' ', t)
    t = re.sub(r'[*_`#>|~]+', '', t)
    t = re.sub(r'^\s*[-•]\s+', '', t, flags=re.M)
    t = re.sub(r'[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]', '', t)
    return re.sub(r'\s+', ' ', t).strip()[:MAX_TEXT]


class LiveVoice:
    def __init__(self, cmd=None):
        self.cmd = cmd or [VOICE_PY, str(WORKER)]
        self.lock = threading.Lock()
        self.proc = None
        self.last = 0.0
        self.starts = 0

    def _spawn(self):
        self.proc = subprocess.Popen(self.cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        self.starts += 1

    def stop(self):
        with self.lock:
            self._kill()

    def _kill(self):
        p, self.proc = self.proc, None
        if p:
            try:
                p.stdin.close(); p.kill(); p.wait(5); p.stdout.close()
            except Exception:
                pass

    def _readline(self):
        out = b''
        while True:
            c = self.proc.stdout.read(1)
            if not c:
                raise RuntimeError('processus voix arrêté')
            if c == b'\n':
                return out
            out += c

    def _readn(self, n):
        buf = b''
        while len(buf) < n:
            c = self.proc.stdout.read(n - len(buf))
            if not c:
                raise RuntimeError('processus voix arrêté')
            buf += c
        return buf

    def call(self, op, data=b'', timeout=60):
        """Un appel à la fois (modèles CPU) ; un processus mort est relancé une fois."""
        with self.lock:
            for attempt in (0, 1):
                if self.proc is None or self.proc.poll() is not None:
                    self._spawn()
                timer = threading.Timer(timeout, self._kill); timer.start()
                try:
                    self.proc.stdin.write(json.dumps({'op': op, 'n': len(data)}).encode() + b'\n' + data)
                    res = json.loads(self._readline())
                    body = self._readn(int(res.get('n', 0))) if res.get('ok') else b''
                    self.last = time.time()
                    return res, body
                except (OSError, RuntimeError, ValueError, AttributeError):
                    self._kill()
                    if attempt:
                        raise RuntimeError('voix locale indisponible')
                finally:
                    timer.cancel()

    def stt(self, wav):
        if not valid_wav(wav):
            raise ValueError('WAV mono 16 kHz 16 bits requis')
        res, _ = self.call('stt', bytes(wav))
        if not res.get('ok'):
            raise RuntimeError(res.get('error') or 'transcription impossible')
        return str(res.get('text') or '').strip()

    def tts(self, text):
        t = speakable(text)
        if not t:
            raise ValueError('rien à dire')
        res, body = self.call('tts', t.encode('utf-8'))
        if not res.get('ok'):
            raise RuntimeError(res.get('error') or 'synthèse impossible')
        return body

    def reap_idle(self):
        """Libère la mémoire (≈ 1 Go) quand le Live n'est plus utilisé."""
        with self.lock:
            if self.proc and time.time() - self.last > IDLE_S:
                self._kill()
