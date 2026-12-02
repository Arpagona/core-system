#!/usr/bin/env python3
"""Processus voix « Live » (interpréteur Hermes qui a faster-whisper et Piper) : modèles chargés UNE fois.

Protocole binaire sur stdin/stdout, 100 % local, aucun réseau :
  entrée : une ligne JSON {"op": "stt"|"tts"|"ping", "n": <octets>}\n puis n octets
           (stt : WAV PCM 16 bits mono ; tts : texte UTF-8)
  sortie : une ligne JSON {"ok": true, ...}\n puis, pour tts, "n" octets de WAV.
"""
import io
import json
import os
import re
import sys
import wave

WHISPER = os.environ.get('MC_WHISPER_MODEL', 'small')
PIPER_VOICE = os.environ.get('LIVE_PIPER_VOICE', os.path.expanduser('~/.hermes/profiles/gpt5/cache/piper-voices/fr_FR-siwis-medium.onnx'))
PROMPT = 'Conversation en français avec GONA, assistante de Thibaud. ARPAGONA, LAB3D, Hermes, Mission Control, Etsy, Kanban.'
# Hallucinations classiques de Whisper sur du bruit ou un silence.
JUNK = re.compile(r"^\W*(sous-titr|merci d'avoir regard|abonnez-vous|amara\.org|\.\.\.)", re.I)

_stt = _tts = None


def stt(wav):
    global _stt
    import numpy as np
    if _stt is None:
        from faster_whisper import WhisperModel
        _stt = WhisperModel(WHISPER, device='cpu', compute_type='int8', cpu_threads=8, local_files_only=True)
    with wave.open(io.BytesIO(wav)) as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError('WAV mono 16 bits requis')
        rate = w.getframerate()
        a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    if rate != 16000:
        raise ValueError('16 kHz requis')
    if len(a) < 16000 * 0.25:
        return ''
    segs, _ = _stt.transcribe(a, language='fr', beam_size=1, vad_filter=True, condition_on_previous_text=False,
                              initial_prompt=PROMPT, no_speech_threshold=0.6)
    text = ' '.join(s.text.strip() for s in segs).strip()
    return '' if JUNK.match(text) else text


def tts(text):
    global _tts
    if _tts is None:
        from piper import PiperVoice
        _tts = PiperVoice.load(PIPER_VOICE)
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(_tts.config.sample_rate)
        for chunk in _tts.synthesize(text):
            w.writeframes(chunk.audio_int16_bytes)
    return buf.getvalue()


def main():
    inp, out = sys.stdin.buffer, sys.stdout.buffer
    while True:
        line = inp.readline()
        if not line:
            return
        try:
            req = json.loads(line)
            n = int(req.get('n', 0))
            data = inp.read(n) if n else b''
            if len(data) != n:
                return
            op = req.get('op')
            if op == 'ping':
                res, body = {'ok': True}, b''
            elif op == 'stt':
                res, body = {'ok': True, 'text': stt(data)}, b''
            elif op == 'tts':
                body = tts(data.decode('utf-8'))
                res = {'ok': True, 'n': len(body)}
            else:
                res, body = {'ok': False, 'error': 'opération inconnue'}, b''
        except Exception as exc:   # une erreur ne tue pas le processus
            res, body = {'ok': False, 'error': str(exc)[:120]}, b''
        out.write(json.dumps(res, ensure_ascii=False).encode() + b'\n' + body)
        out.flush()


if __name__ == '__main__':
    main()
