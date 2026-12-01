#!/usr/bin/python3
"""Synchronisation du fil Mission Control avec le DM Telegram privé du propriétaire (opt-in).

Principes
- Le fil (backend API, historique T1/T2, chat.db) reste la source canonique : Telegram est une interface secondaire.
- Un seul consommateur Telegram : la passerelle Hermes (elle seule lit les messages entrants). Ce module n'appelle
  jamais getUpdates ; il n'envoie que des messages sortants (sendMessage) depuis une file persistante.
- Entrant : le plugin de la passerelle (plugin/mc-telegram-sync) transmet le texte du DM privé à /api/telegram/inbound ;
  le message entre dans le même fil (même session Hermes, même idempotence) puis la réponse revient dans le DM.
- Sortant : réponses de l'agent, comptes rendus de fond (T1/T2), notes de reply ; écho des messages tapés dans MC.
- Activation explicite : fichier telegram_sync.json (enabled=true) créé par `telegram_sync.py enable`. Sans lui, tout passe
  par la passerelle comme avant (passthrough).
- Panne Telegram : la file attend et réessaie (backoff) sans jamais bloquer le fil ; après une longue coupure, un seul
  message de reprise remplace la rafale.

Jamais de secret dans les journaux : le jeton du bot n'est lu qu'au moment de l'envoi.
"""
import json
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API_BASE = 'https://api.telegram.org'
CHUNK = 3800                 # sendMessage accepte 4096 caractères ; marge pour l'encodage
STALE_S = 300                # un message en attente plus longtemps que ça fait partie d'une « reprise »
BURST = 6                    # au-delà de ce nombre de messages en attente après une coupure : un seul résumé
EXPIRE_S = 6 * 3600          # on n'envoie plus un message vieux de plus de 6 h (il reste dans Mission Control)
SEND_TIMEOUT = 8
# Commandes du DM traduites vers le fil MC (les autres restent natives à la passerelle : /restart, /approve, ...).
MC_COMMANDS = {'new', 'reset', 'stop', 'status', 'help', 'model', 'reasoning', 'seuil'}
MEDIA_TAG = re.compile(r'^\s*MEDIA:\S+\s*$', re.M)

SCHEMA = """
create table if not exists tg_outbox(id integer primary key autoincrement, key text not null unique, kind text not null,
  text text not null, ref text, created real not null, state text not null default 'pending',
  attempts integer not null default 0, next_at real not null default 0, tg_message_id integer, error text);
create index if not exists tg_outbox_state on tg_outbox(state, id);
create table if not exists tg_inbound(key text primary key, created real not null, outcome text);
"""


def read_env_value(env_file, name):
    try:
        for line in Path(env_file).read_text(encoding='utf-8').splitlines():
            if line.startswith(name + '='):
                return line.split('=', 1)[1].strip().strip('"\'')
    except OSError:
        pass
    return ''


def clean_for_telegram(text):
    """Texte brut lisible : pas de gras Markdown, les fichiers joints ne passent pas (limite documentée)."""
    text = MEDIA_TAG.sub('📎 (fichier joint : à ouvrir dans Mission Control)', text or '')
    return text.replace('**', '').strip()


def chunks(text, size=CHUNK):
    text = text.strip()
    while text:
        if len(text) <= size:
            yield text
            return
        cut = text.rfind('\n', 0, size)
        if cut < size // 2:
            cut = text.rfind(' ', 0, size)
        if cut < size // 2:
            cut = size
        yield text[:cut].rstrip()
        text = text[cut:].lstrip()


class TelegramSync:
    def __init__(self, backend, config_path, env_file, api_base=API_BASE, clock=time.time):
        self.be = backend
        self.config_path = Path(config_path)
        self.env_file = Path(env_file)
        self.api_base = api_base.rstrip('/')
        self.clock = clock
        self._lock = threading.RLock()
        self._thread = None
        self.last_error = ''
        with self.be._db() as c:
            c.executescript(SCHEMA)

    # -- configuration (relue à chaque appel : activer/couper ne demande aucun redémarrage) -------------
    def config(self):
        try:
            cfg = json.loads(self.config_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return {'enabled': False}
        if not isinstance(cfg, dict) or cfg.get('enabled') is not True or not str(cfg.get('chat_id') or '').isdigit():
            return {'enabled': False}
        return {'enabled': True, 'chat_id': str(cfg['chat_id']), 'enabled_at': float(cfg.get('enabled_at') or 0),
                'mirror_mc_user': cfg.get('mirror_mc_user', True) is not False}

    def enabled(self):
        return self.config()['enabled']

    # -- sortant : file persistante ----------------------------------------------------------------------
    def mirror(self, kind, text, key, ref=None):
        """Met un message en file pour le DM. Idempotent (clé unique) ; ne lève jamais vers le fil."""
        cfg = self.config()
        if not cfg['enabled'] or not (text or '').strip():
            return False
        if kind == 'user':
            if not cfg['mirror_mc_user']:
                return False
            text = '🖥️ Depuis Mission Control : ' + text
        body = clean_for_telegram(text)
        if not body:
            return False
        now = self.clock()
        with self._lock, self.be._db() as c:
            cur = c.execute('insert or ignore into tg_outbox(key,kind,text,ref,created,next_at) values(?,?,?,?,?,0)',
                            (key, kind, body, json.dumps(ref, ensure_ascii=False) if ref else None, now))
            return bool(cur.rowcount)

    def _token(self):
        return read_env_value(self.env_file, 'TELEGRAM_BOT_TOKEN')

    def _post(self, method, payload):
        token = self._token()
        if not token:
            raise OSError('jeton du bot absent')
        req = urllib.request.Request('%s/bot%s/%s' % (self.api_base, token, method),
                                     data=json.dumps(payload).encode('utf-8'),
                                     headers={'Content-Type': 'application/json'}, method='POST')
        with urllib.request.urlopen(req, timeout=SEND_TIMEOUT) as resp:
            return json.load(resp)

    def pump_once(self):
        """Envoie ce qui est dû, dans l'ordre. S'arrête au premier échec (l'ordre prime). Renvoie le nombre envoyé."""
        cfg = self.config()
        if not cfg['enabled']:
            return 0
        now = self.clock()
        with self.be._db() as c:
            c.execute("update tg_outbox set state='expired' where state='pending' and created<?", (now - EXPIRE_S,))
            c.execute("update tg_outbox set state='expired' where state='pending' and created<?", (cfg['enabled_at'],))
            rows = c.execute("select * from tg_outbox where state='pending' order by id limit 50").fetchall()
        if not rows:
            return 0
        if len(rows) > BURST and now - rows[0]['created'] > STALE_S:
            return self._collapse(cfg, rows)
        sent = 0
        for r in rows:
            if r['next_at'] > now:
                break
            if not self._deliver(cfg, r):
                break
            sent += 1
        return sent

    def _collapse(self, cfg, rows):
        """Après une longue coupure : pas de tempête d'historique, un seul message de reprise."""
        last = next((r for r in reversed(rows) if r['kind'] == 'assistant'), rows[-1])
        digest = ('⏯️ Reprise de la synchronisation : %d messages sont arrivés pendant l\'interruption. '
                  'Tout le fil est dans Mission Control.\nDernière réponse : %s') % (len(rows), last['text'][:600])
        try:
            self._post('sendMessage', {'chat_id': cfg['chat_id'], 'text': digest, 'disable_web_page_preview': True})
        except (urllib.error.URLError, OSError, ValueError):
            self._backoff(rows[0]['id'], rows[0]['attempts'], 'réseau')
            return 0
        with self.be._db() as c:
            c.executemany("update tg_outbox set state='collapsed' where id=?", [(r['id'],) for r in rows])
        self.last_error = ''
        return 1

    def _backoff(self, row_id, attempts, why):
        self.last_error = why
        with self.be._db() as c:
            c.execute('update tg_outbox set attempts=?, next_at=?, error=? where id=?',
                      (attempts + 1, self.clock() + min(300, 5 * 2 ** min(attempts, 6)), why, row_id))

    def _deliver(self, cfg, r):
        last_id = None
        try:
            for part in chunks(r['text']):
                res = self._post('sendMessage', {'chat_id': cfg['chat_id'], 'text': part, 'disable_web_page_preview': True})
                last_id = (res.get('result') or {}).get('message_id', last_id)
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                try:
                    wait = int(json.load(exc).get('parameters', {}).get('retry_after', 5))
                except (ValueError, OSError, AttributeError):
                    wait = 5
                finally:
                    exc.close()
                with self.be._db() as c:
                    c.execute('update tg_outbox set next_at=?, error=? where id=?', (self.clock() + wait + 1, 'limite de débit', r['id']))
                self.last_error = 'limite de débit'
                return False
            exc.close()
            if exc.code in (400, 403):   # refus définitif (chat bloqué, texte rejeté) : inutile de réessayer
                with self.be._db() as c:
                    c.execute("update tg_outbox set state='failed', error=? where id=?", ('HTTP %d' % exc.code, r['id']))
                self.last_error = 'HTTP %d' % exc.code
                return True
            self._backoff(r['id'], r['attempts'], 'HTTP %d' % exc.code)
            return False
        except (urllib.error.URLError, OSError, ValueError):
            self._backoff(r['id'], r['attempts'], 'réseau')
            return False
        with self.be._db() as c:
            c.execute("update tg_outbox set state='sent', tg_message_id=?, error=null where id=?", (last_id, r['id']))
        self.last_error = ''
        return True

    def start(self, interval=2):
        def loop():
            while True:
                try:
                    self.pump_once()
                except Exception:
                    pass
                time.sleep(interval)
        self._thread = threading.Thread(target=loop, daemon=True, name='mc-telegram-out')
        self._thread.start()

    # -- entrant -------------------------------------------------------------------------------------------
    def _seen(self, key, outcome):
        with self._lock, self.be._db() as c:
            return not c.execute('insert or ignore into tg_inbound(key,created,outcome) values(?,?,?)',
                                 (key, self.clock(), outcome)).rowcount

    def _task_of_reply(self, reply_to_id):
        if not reply_to_id:
            return None
        with self.be._db() as c:
            r = c.execute('select ref from tg_outbox where tg_message_id=? and ref is not null', (reply_to_id,)).fetchone()
        try:
            ref = json.loads(r['ref']) if r else {}
        except ValueError:
            return None
        if ref.get('type') in ('kanban', 'checkpoint') and ref.get('task'):
            return ref['task']
        return None

    def inbound(self, p):
        """Décide du sort d'un message du DM : {'action': 'handled'|'passthrough', ...}.
        passthrough = la passerelle le traite comme avant (désactivé, autre destinataire, média, commande native)."""
        cfg = self.config()
        if not cfg['enabled']:
            return {'action': 'passthrough', 'reason': 'disabled'}
        chat, user = str(p.get('chat_id') or ''), str(p.get('user_id') or '')
        if chat != cfg['chat_id'] or user != cfg['chat_id'] or p.get('chat_type') not in (None, '', 'dm', 'private'):
            return {'action': 'passthrough', 'reason': 'not-owner-dm'}
        text, mid = p.get('text'), str(p.get('message_id') or '')
        if not isinstance(text, str) or not text.strip() or not re.fullmatch(r'\d{1,20}', mid):
            return {'action': 'passthrough', 'reason': 'not-text'}
        key = 'tg-%s-%s' % (chat, mid)
        stripped = text.strip()
        if stripped.startswith('/'):
            name = stripped.split()[0][1:].split('@')[0].lower()
            if name not in MC_COMMANDS:
                return {'action': 'passthrough', 'reason': 'native-command'}
            if self._seen(key, 'command'):
                return {'action': 'handled', 'duplicate': True}
            sid = self.be.active_id()
            rest = stripped.split(None, 1)[1] if len(stripped.split(None, 1)) > 1 else ''
            try:
                out = self.be.command(sid, ('/' + name + ' ' + rest).strip())
            except Exception:
                out = {'ok': False, 'error': 'Commande non traitée ; réessaie depuis Mission Control.'}
            reply = out.get('text') or out.get('error')
            if out.get('kind') == 'reasoning':
                reply = 'Raisonnement actuel : %s. Niveaux : %s.' % (out.get('current') or 'défaut', ', '.join(out.get('levels') or []))
            if not reply:
                reply = 'Modèle : %s (liste complète dans Mission Control).' % (out.get('model') or 'défaut du profil') if name == 'model' else 'Commande /%s traitée.' % name
            self.mirror('assistant', reply, 'c:' + key)
            self.be._publish(sid, {'type': 'refresh'})
            return {'action': 'handled', 'command': name}
        quote = p.get('reply_to_text')
        reply_id = p.get('reply_to_message_id')
        task = self._task_of_reply(int(reply_id)) if str(reply_id or '').isdigit() else None
        sid = self.be.active_id()
        if self._seen(key, 'task' if task else 'text'):
            return {'action': 'handled', 'duplicate': True}
        if task and self.be.tasks:
            try:
                self.be.reply_to_task(sid, text, key, task, origin='tg')
                return {'action': 'handled', 'task': task}
            except Exception:
                self.mirror('notice', '⚠️ Ta réponse à la tâche %s n\'a pas pu être transmise. Réessaie depuis Mission Control.' % task, 'e:' + key)
                return {'action': 'handled', 'error': 'task-reply'}
        if isinstance(quote, str) and quote.strip():
            text = '[Replying to: "%s"]\n%s' % (quote.strip()[:300], text)
        self.be.send(sid, text, key, origin='tg')
        return {'action': 'handled', 'submission': key}

    # -- exploitation ----------------------------------------------------------------------------------------
    def status(self):
        cfg = self.config()
        with self.be._db() as c:
            counts = {r['state']: r['n'] for r in c.execute('select state, count(*) n from tg_outbox group by state')}
        return {'enabled': cfg['enabled'], 'outbox': counts, 'last_error': self.last_error}


def plugin_problems(profile):
    """Le plugin doit vivre dans le dossier du PROFIL (un gestionnaire de plugins par profil dans la passerelle
    multiplex) et figurer dans plugins.enabled de ce profil. Retourne la liste des manques."""
    out = []
    if not (Path(profile) / 'plugins' / 'mc-telegram-sync' / '__init__.py').is_file():
        out.append('plugin absent de %s/plugins/mc-telegram-sync' % profile)
    try:
        cfg = (Path(profile) / 'config.yaml').read_text(encoding='utf-8')
    except OSError:
        cfg = ''
    if not re.search(r'^\s*-\s*mc-telegram-sync\s*$', cfg, re.M):
        out.append('mc-telegram-sync absent de plugins.enabled du profil')
    return out


def _cli(argv):
    import config
    cfg_path = config.DATA_DIR / 'telegram_sync.json'
    env_file = config.PROFILE / '.env'
    cmd = argv[1] if len(argv) > 1 else 'status'
    if cmd == 'enable':
        ids = [x.strip() for x in read_env_value(env_file, 'TELEGRAM_ALLOWED_USERS').split(',') if x.strip()]
        if len(ids) != 1 or not ids[0].isdigit():
            print('Refus : il faut exactement un utilisateur Telegram autorisé (propriétaire).')
            return 2
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg_path.write_text(json.dumps({'enabled': True, 'chat_id': ids[0], 'enabled_at': time.time(), 'mirror_mc_user': True}))
        cfg_path.chmod(0o600)
        print('Synchronisation activée pour le DM du propriétaire.')
        for m in plugin_problems(config.PROFILE):
            print('ATTENTION : %s ; le DM ne sera pas routé vers MC (hermes -p <profil> plugins enable mc-telegram-sync).' % m)
    elif cmd == 'disable':
        try:
            cfg = json.loads(cfg_path.read_text())
        except (OSError, ValueError):
            cfg = {}
        cfg['enabled'] = False
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg_path.write_text(json.dumps(cfg))
        print('Synchronisation coupée : le DM repasse entièrement par la passerelle.')
    else:
        try:
            cfg = json.loads(cfg_path.read_text())
        except (OSError, ValueError):
            cfg = {}
        print('activée' if cfg.get('enabled') is True else 'coupée')
        for m in plugin_problems(config.PROFILE):
            print('ATTENTION : %s' % m)
    return 0


if __name__ == '__main__':
    sys.exit(_cli(sys.argv))
