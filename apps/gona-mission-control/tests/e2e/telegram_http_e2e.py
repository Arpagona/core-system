"""Parcours HTTP complet (simulé : faux moteur Hermes + faux Telegram, base jetable) du serveur MC réel avec la synchro Telegram.
Usage : python3 tests/e2e/telegram_http_e2e.py   -> code 0 et 'E2E OK' si tout passe."""
import http.client, http.server, json, os, sys, tempfile, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tests'))
tmp = Path(tempfile.mkdtemp(prefix='mc-tg-e2e-', dir=os.environ.get('TMPDIR')))
(tmp / 'token').write_text('e2e-token'); (tmp / '.env').write_text('TELEGRAM_BOT_TOKEN=1:E2E\n')
os.environ.update(GONA_MC_BACKEND='api', GONA_MC_DATA_DIR=str(tmp), GONA_MC_TOKEN_FILE=str(tmp / 'token'), GONA_MC_LEGACY_TOKEN_FILE=str(tmp / 'token'),
                  GONA_MC_BRIDGE_KEY_FILE='', GONA_MC_FEED='0', GONA_MC_TASKS='0', GONA_MC_TG_ENV_FILE=str(tmp / '.env'))
from test_backend_api import FakeHermes            # noqa: E402  (importe aussi server avec l'environnement ci-dessus)
from test_telegram_sync import FakeTelegram        # noqa: E402
hermes = http.server.ThreadingHTTPServer(('127.0.0.1', 0), FakeHermes); tgsrv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), FakeTelegram)
for s_ in (hermes, tgsrv): threading.Thread(target=s_.serve_forever, daemon=True).start()
import server  # noqa: E402
server.API.client.base_url = 'http://127.0.0.1:%d' % hermes.server_port; server.TG.api_base = 'http://127.0.0.1:%d' % tgsrv.server_port
srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler); srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()
H = {'X-Gona': '1', 'X-MC-Token': 'e2e-token', 'Content-Type': 'application/json'}


def call(method, path, body=None, headers=H):
    c = http.client.HTTPConnection('127.0.0.1', srv.server_port, timeout=10)
    c.request(method, path, json.dumps(body) if body is not None else None, headers); r = c.getresponse()
    data = json.loads(r.read() or b'{}'); c.close(); return r.status, data


def until(cond, what, t=10):
    end = time.time() + t
    while time.time() < end:
        if cond(): return
        time.sleep(0.1)
    raise SystemExit('ÉCHEC : ' + what)


def check(cond, what):
    print(('ok   ' if cond else 'FAIL ') + what)
    if not cond: raise SystemExit(1)


msg = lambda text, mid, **k: dict({'chat_id': '1000001', 'user_id': '1000001', 'chat_type': 'dm', 'message_id': str(mid), 'text': text}, **k)
check(call('POST', '/api/telegram/inbound', msg('x', 1), {'X-Gona': '1', 'Content-Type': 'application/json'})[0] == 401, 'inbound sans jeton refusé (401)')
check(call('POST', '/api/telegram/inbound', msg('x', 1))[1].get('reason') == 'disabled', 'non activé : passthrough, la passerelle garde la main')
(tmp / 'telegram_sync.json').write_text(json.dumps({'enabled': True, 'chat_id': '1000001', 'enabled_at': time.time() - 1}))
sid = call('GET', '/api/channels')[1]['channels'][0]['session']
check(call('POST', '/api/telegram/inbound', msg('depuis le téléphone', 2, chat_id='999', user_id='999'))[1]['action'] == 'passthrough', 'autre destinataire : passthrough')
check(call('POST', '/api/chat', {'id': sid, 'text': 'depuis le Mac', 'submission_id': 'imac-mc-e2e00001'})[0] == 200, 'message MC accepté')
until(lambda: call('GET', '/api/channel/reply?id=%s&submission=imac-mc-e2e00001' % sid)[1].get('state') == 'ready', 'réponse MC')
check(call('POST', '/api/telegram/inbound', msg('suite depuis Telegram', 3))[1] == {'action': 'handled', 'submission': 'tg-1000001-3'}, 'suite Telegram acceptée')
until(lambda: call('GET', '/api/channel/reply?id=%s&submission=tg-1000001-3' % sid)[1].get('state') == 'ready', 'réponse à la suite Telegram')
check(call('POST', '/api/telegram/inbound', msg('suite depuis Telegram', 3))[1].get('duplicate') is True, 'rejeu : aucun doublon')
msgs = call('GET', '/api/channel/messages?id=' + sid)[1]['messages']
check([m['role'] for m in msgs] == ['user', 'assistant', 'user', 'assistant'] and msgs[2].get('origin') == 'telegram', 'fil unique MC (4 messages, origine Telegram marquée)')
check(len({r['session'] for r in FakeHermes.runs.values()}) == 1 and FakeHermes.started == 2, 'une seule session Hermes, 2 inférences (pas de second agent)')
until(lambda: len(FakeTelegram.sent) == 3, 'envois Telegram')
check([m['text'] for m in FakeTelegram.sent] == ['🖥️ Depuis Mission Control : depuis le Mac', 'Bonjour depuis le Mac', 'Bonjour suite depuis Telegram'], 'DM : écho MC + 2 réponses, dans l\'ordre')
FakeTelegram.mode = 'down'
t0 = time.time(); call('POST', '/api/chat', {'id': sid, 'text': 'pendant la panne', 'submission_id': 'imac-mc-e2e00002'})
until(lambda: call('GET', '/api/channel/reply?id=%s&submission=imac-mc-e2e00002' % sid)[1].get('state') == 'ready', 'MC répond pendant la panne Telegram')
check(time.time() - t0 < 5, 'panne Telegram : MC répond sans attendre')
check(call('GET', '/api/telegram/status')[1]['outbox'].get('pending') == 2, 'file en attente pendant la panne')
FakeTelegram.mode = 'ok'; server.TG.be._db().__enter__().execute('update tg_outbox set next_at=0').connection.commit()
until(lambda: len(FakeTelegram.sent) == 5, 'reprise après panne')
check(call('GET', '/api/telegram/status')[1]['outbox'] == {'sent': 5}, 'reprise : 2 messages en retard envoyés, pas de rafale ni doublon')
print('E2E OK', tmp)
