"""Live rapide (voie A) — Realtime OpenAI via le jeton OAuth Codex de l'abonnement. Désactivé par défaut (réglage).

Règles : jamais de clé API ni de moyen de paiement ; le jeton Codex est lu en LECTURE SEULE (pas de rafraîchissement :
la rotation appartient à Hermes) ; le navigateur ne voit aucun secret. Le serveur crée la clé éphémère (client_secrets)
puis relaie la signalisation WebRTC (SDP) ; le média va directement navigateur ↔ OpenAI. Tout échec = RtError et le client
bascule sur la voie B (Whisper + Piper + Hermes). Coupure : GONA_MC_LIVE_RT=0.
"""
import base64
import json
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

API = os.environ.get('LIVE_RT_API', 'https://api.openai.com/v1').rstrip('/')
MODEL = os.environ.get('LIVE_RT_MODEL', 'gpt-realtime')
VOICE = os.environ.get('LIVE_RT_VOICE', 'marin')
AUTH_FILE = Path(os.environ.get('LIVE_RT_AUTH_FILE', str(Path.home() / '.hermes/auth.json')))
TIMEOUT_S = float(os.environ.get('LIVE_RT_TIMEOUT_S', '15'))
COOLDOWN_S = int(os.environ.get('LIVE_RT_COOLDOWN_S', '600'))   # pause après quota épuisé / jeton refusé
MAX_SDP = 60_000
UA = 'codex_cli_rs/0.1'

TOOL = {
    'type': 'function', 'name': 'delegate_to_hermes',
    'description': ("Confie la demande de l'utilisateur à Hermes (l'agent GONA : mémoire, agenda, mails, fichiers, recherche, "
                    "outils). À appeler pour TOUT sujet autre qu'une simple politesse. Renvoie la réponse à dire à voix haute."),
    'parameters': {'type': 'object', 'properties': {'request': {'type': 'string', 'description': "La demande de l'utilisateur, fidèle à ses mots."}},
                   'required': ['request']},
}
INSTRUCTIONS = (
    "Tu es la voix de GONA, l'assistante personnelle de Thibaud. Tu parles français, à l'oral : une à trois phrases courtes, "
    "chaleureuses, sans liste ni markdown. Tu ne sais rien par toi-même et tu n'as aucun accès direct : ni heure, ni date, ni agenda, "
    "ni mails, ni météo, ni fichiers, ni faits. Hermes, l'agent de GONA, sait tout cela. "
    "RÈGLE ABSOLUE : à toute demande, question ou ordre, tu appelles l'outil delegate_to_hermes dans cette même réponse, avec les mots de "
    "l'utilisateur, SANS rien ajouter. Seules exceptions : un simple bonjour, au revoir ou merci. Ne dis jamais « je ne peux pas » : appelle l'outil. "
    "Avant l'appel, dis seulement quelques mots d'attente (« Je regarde », « Un instant »). "
    "Tu n'annonces JAMAIS une action, une vérification, une recherche ou une enquête si tu n'appelles pas delegate_to_hermes dans la même réponse. "
    "Interdit sans appel d'outil : « je viens de lancer », « j'ai lancé », « je vérifie », « je suis dessus », « je m'en occupe », "
    "« je te tiens au courant », « je te préviens dès que ». Ce serait un mensonge. "
    "Si Thibaud dit seulement « mhm », « oui », « ok » ou demande « t'es toujours dessus ? » pendant qu'un travail est en cours, "
    "réponds au plus « Oui, je suis là » ou « Ça travaille encore » : n'invente aucune action et ne promets aucun rappel. "
    "Quand tu reçois le résultat de l'outil, dis-le à l'oral, fidèlement, sans rien inventer ni ajouter. S'il indique une erreur, dis-la simplement."
)


class RtError(Exception):
    """Échec du Live rapide : le client doit basculer sur la voie B. `code` ne contient jamais de secret."""
    def __init__(self, code, status=0, message=''):
        super().__init__(code)
        self.code, self.status, self.message = code, status, message[:200]


def _claims(tok):
    try:
        p = tok.split('.')[1]
        return json.loads(base64.urlsafe_b64decode(p + '=' * (-len(p) % 4)))
    except (IndexError, ValueError):
        return {}


def read_token(path=None, now=None):
    """Jeton d'accès Codex (lecture seule). RtError si absent ou expiré."""
    try:
        a = json.loads(Path(path or AUTH_FILE).read_text())
        tok = a['providers']['openai-codex']['tokens']['access_token']
    except (OSError, ValueError, KeyError, TypeError):
        raise RtError('no_token')
    if not isinstance(tok, str) or tok.count('.') != 2:
        raise RtError('no_token')
    exp = _claims(tok).get('exp')
    if isinstance(exp, (int, float)) and exp < (now or time.time()) + 30:
        raise RtError('token_expired')
    return tok


def session_config():
    return {'session': {
        'type': 'realtime', 'model': MODEL, 'instructions': INSTRUCTIONS, 'output_modalities': ['audio'],
        'audio': {'input': {'transcription': {'model': 'gpt-4o-mini-transcribe', 'language': 'fr'},
                            'noise_reduction': {'type': 'near_field'},
                            'turn_detection': {'type': 'server_vad', 'silence_duration_ms': 500, 'create_response': True, 'interrupt_response': True}},
                  'output': {'voice': VOICE}},
        'tools': [TOOL], 'tool_choice': 'auto'}}


def _error_code(raw):
    try:
        e = json.loads(raw).get('error') or {}
        return str(e.get('code') or e.get('type') or '')[:60], str(e.get('message') or '')
    except (ValueError, AttributeError):
        return '', ''


def _post(url, headers, data, timeout):
    req = urllib.request.Request(url, data=data, headers=dict(headers, **{'User-Agent': UA}), method='POST')
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        raw = e.read(4000)
        code, msg = _error_code(raw)
        if e.code == 401 or code in ('insufficient_quota', 'billing_not_active'):
            raise RtError(code or 'unauthorized', e.code, msg)
        raise RtError(code or ('http_%d' % e.code), e.code, msg)
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        raise RtError('network', 0, str(getattr(e, 'reason', e)))


class LiveRealtime:
    def __init__(self, auth_file=None, post=None):
        self.auth_file, self.post = auth_file, post or _post
        self.cooldown_until = 0.0
        self.last = {}
        self.lock = threading.Lock()

    @staticmethod
    def enabled():
        return os.environ.get('GONA_MC_LIVE_RT', '1') != '0'

    def available(self):
        """Proposé dans l'interface : fonction active, jeton présent, pas en pause après une erreur de quota."""
        if not self.enabled():
            return False
        try:
            read_token(self.auth_file)
        except RtError as e:
            return e.code == 'token_expired'   # expiré : Hermes le rafraîchira ; on reste proposé, le repli B couvre l'intervalle
        return True

    def offer(self, sdp):
        """SDP du navigateur → SDP de la réponse OpenAI. Lève RtError (repli sur B)."""
        if not self.enabled():
            raise RtError('disabled')
        if not (isinstance(sdp, str) and sdp.startswith('v=0') and len(sdp) <= MAX_SDP):
            raise RtError('bad_sdp')
        if time.time() < self.cooldown_until:
            raise RtError('cooldown')
        t0 = time.time()
        try:
            tok = read_token(self.auth_file)
            st, raw = self.post(API + '/realtime/client_secrets', {'Authorization': 'Bearer ' + tok, 'Content-Type': 'application/json'},
                                json.dumps(session_config()).encode(), TIMEOUT_S)
            secret = json.loads(raw).get('value')
            if not isinstance(secret, str) or not secret:
                raise RtError('no_secret', st)
            t1 = time.time()
            st, answer = self.post(API + '/realtime/calls', {'Authorization': 'Bearer ' + secret, 'Content-Type': 'application/sdp'},
                                   sdp.encode(), TIMEOUT_S)
            answer = answer.decode('utf-8', 'replace')
            if not answer.startswith('v=0'):
                raise RtError('bad_answer', st)
        except RtError as e:
            if e.code in ('insufficient_quota', 'billing_not_active', 'unauthorized', 'no_token') or e.status == 401:
                self.cooldown_until = time.time() + COOLDOWN_S
            self.last = {'ok': False, 'code': e.code, 'status': e.status, 'ts': time.time()}
            raise
        self.last = {'ok': True, 'mint_s': round(t1 - t0, 2), 'calls_s': round(time.time() - t1, 2), 'ts': time.time()}
        return {'sdp': answer, 'model': MODEL}

