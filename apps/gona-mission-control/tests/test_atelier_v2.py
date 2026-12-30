"""Tests L'Atelier V2 : monde DÉMO, commandes, flux SSE, mode RÉEL (lecture + garde-fous).

Python système sans pytest : chaque `test_*` s'exécute aussi en script direct.
"""
import json
import re
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import atelier_monde as monde  # noqa: E402
import atelier_projection as ap  # noqa: E402
import atelier_reel as reel  # noqa: E402

from test_atelier_projection import base as base_sql  # noqa: E402


# -- monde DÉMO -----------------------------------------------------------------------------------
class Horloge:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def demo_horloge():
    d = monde.MondeDemo()
    h = Horloge(d.t0)
    d.horloge = h
    return d, h


def avancer(d, h, dt, pas=0.25, apres=None):
    fin = h.t + dt
    while h.t < fin:
        h.t = min(fin, h.t + pas)
        d.tick(h.t)
        if apres:
            apres(d, h)


def test_demo_scenario_ordre_vers_archives():
    d, h = demo_horloge()
    vus = []

    def noter(dd, hh):
        t = [x for x in dd.snapshot()['taches'] if x['id'] == 'of-1'][0]
        vus.append((t['zone'], t['etat'], t['porteur']))

    avancer(d, h, 40, apres=noter)
    zones = {v[0] for v in vus}
    assert 'reception' in zones and 'production' in zones and 'atoi' in zones, zones
    assert any(v[2] in ('astra', 'ds') for v in vus), 'aucun portage : le dossier ne passe pas d’un agent à l’autre'
    assert any(v[1] == 'transit' for v in vus), 'le dossier doit être porté entre deux postes'
    s = d.snapshot()
    tache = [x for x in s['taches'] if x['id'] == 'of-1'][0]
    assert tache['zone'] == 'atoi' and tache['etat'] == 'attente_decision' and d.phase == 'attente'
    # décision humaine (démonstration)
    r = d.valider('of-1')
    assert r['ok'] is True
    avancer(d, h, 25)
    s = d.snapshot()
    tache = [x for x in s['taches'] if x['id'] == 'of-1'][0]
    assert tache['disparue'] is True and tache['zone'] == 'archive'
    assert all(e['fait'] for e in tache['etapes']), 'toutes les étapes doivent être faites'
    ids = [e['id'] for e in d.events]
    assert ids == sorted(ids) and len(ids) == len(set(ids)), 'événements non uniques ou désordonnés'
    for a in s['agents']:
        assert a['etat'] != 'travail', 'aucun agent ne doit simuler le travail une fois la scène finie'


def test_demo_consigne_prise_en_compte_sans_faux_travail():
    d, h = demo_horloge()
    r = d.commander('consigne', {'agent': 'ds', 'texte': 'Priorité au plan de coupe'})
    assert r['ok'] and r['etat'] == 'deposee'
    s = d.snapshot()
    assert s['consignes'][0]['etat'] == 'deposee'
    assert [a for a in s['agents'] if a['id'] == 'ds'][0]['etat'] == 'attente'
    avancer(d, h, 2)
    s = d.snapshot()
    c = s['consignes'][0]
    assert c['etat'] == 'prise_en_compte'
    ds = [a for a in s['agents'] if a['id'] == 'ds'][0]
    assert ds['consigne']['etat'] == 'prise_en_compte'
    assert ds['etat'] == 'attente', 'une consigne prise en compte ne doit pas simuler le travail'
    assert any('prise en compte' in x['texte'].lower() for x in s['taches'][0]['historique'])


def test_demo_priorite_ordre_refus():
    d, h = demo_horloge()
    assert d.commander('priorite', {'tache': 'of-1', 'priorite': 5})['ok']
    s = d.snapshot()
    assert s['taches'][0]['priorite'] == 5
    r = d.commander('ordre', {'titre': 'Ordre de fabrication — étau de bridage'})
    assert r['ok'] and r['tache'] == 'demo/of-2'
    s = d.snapshot()
    assert any(t['id'] == 'of-2' and t['zone'] == 'reception' for t in s['taches'])
    assert not d.commander('ordre', {'titre': 'ab'})['ok']
    assert not d.commander('valider', {'tache': 'of-2'})['ok'], 'on ne valide pas un dossier hors du bureau À toi'


def test_demo_refus_retour_en_production():
    d, h = demo_horloge()
    avancer(d, h, 40, pas=0.2)
    assert d.phase == 'attente'
    r = d.refuser('of-1')
    assert r['ok']
    vu_production = []

    def noter(dd, hh):
        t = dd.snapshot()['taches'][0]
        vu_production.append((t['zone'], t['etat']))

    avancer(d, h, 40, pas=0.2, apres=noter)
    assert ('production', 'en_production') in vu_production, 'après refus, le dossier doit repartir en production'
    t = d.snapshot()['taches'][0]
    assert t['zone'] == 'atoi' and t['etat'] == 'attente_decision'
    assert t['etapes'][4]['fait'] is True


# -- HTTP : commandes + SSE -----------------------------------------------------------------------
def _serveur(banc):
    import atelier_bench as ab
    ab.Handler.banc = banc
    srv = ab.ThreadingHTTPServer(('127.0.0.1', 0), ab.Handler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, srv.server_address[1]


def test_http_commandes_et_flux_sans_doublon():
    tmp = Path(tempfile.mkdtemp())
    cfg = base_sql(tmp, [dict(id='t_a', title='A', status='ready', assignee='gpt5', tenant='arpagona', created_at=1)])
    import atelier_bench as ab
    banc = ab.Banc(cfg, token='jeton', mode_reel=False)
    srv, port = _serveur(banc)
    base = 'http://127.0.0.1:%d' % port
    try:
        with urllib.request.urlopen(base + '/api/atelier/snapshot?monde=demo') as r:
            s0 = json.loads(r.read())
        curseur0 = s0['curseur']

        def poster(corps, jeton='jeton'):
            req = urllib.request.Request(base + '/api/atelier/cmd', data=json.dumps(corps).encode(),
                                         headers={'Content-Type': 'application/json', 'X-Atelier-Token': jeton}, method='POST')
            with urllib.request.urlopen(req) as r:
                return json.loads(r.read())

        rep = poster({'monde': 'demo', 'commande': 'consigne', 'agent': 'ds', 'texte': 'consigne de test'})
        assert rep['ok'] and rep['etat'] == 'deposee'
        assert poster({'monde': 'demo', 'commande': 'priorite', 'tache': 'of-1', 'priorite': 3})['ok']
        rep = poster({'monde': 'demo', 'commande': 'inconnue'})
        assert rep['ok'] is False

        # Rattrapage SSE : on lit les événements depuis le curseur initial (sans doublon).
        attendus = [e['id'] for e in banc.demo.events if e['id'] > curseur0]
        assert attendus, 'les commandes doivent avoir produit des événements'
        req = urllib.request.Request(base + '/api/atelier/events?monde=demo&apres=%d' % curseur0)
        with urllib.request.urlopen(req, timeout=10) as r:
            assert r.headers.get('Content-Type', '').startswith('text/event-stream')
            vus = []
            while len(vus) < len(attendus):
                ligne = r.readline()
                if not ligne:
                    break
                if ligne.startswith(b'id:'):
                    vus.append(int(ligne.split(b':')[1]))
        assert vus == attendus, (vus, attendus)
        # Deuxième lecture depuis le même curseur : mêmes ids, aucun saut, aucun doublon.
        with urllib.request.urlopen(base + '/api/atelier/events?monde=demo&apres=%d' % curseur0, timeout=10) as r:
            vus2 = []
            while len(vus2) < len(attendus):
                ligne = r.readline()
                if not ligne:
                    break
                if ligne.startswith(b'id:'):
                    vus2.append(int(ligne.split(b':')[1]))
        assert vus2 == vus
        # Le snapshot reflète la consigne et la priorité.
        with urllib.request.urlopen(base + '/api/atelier/snapshot?monde=demo') as r:
            s1 = json.loads(r.read())
        assert s1['consignes'][-1]['texte'] == 'consigne de test'
        assert s1['taches'][0]['priorite'] == 3
    finally:
        srv.shutdown()
        srv.server_close()


# -- mode RÉEL : normalisation + garde-fous ---------------------------------------------------------
def test_reel_snapshot_et_gardefous():
    tmp = Path(tempfile.mkdtemp())
    maintenant = time.time()
    cfg = base_sql(tmp, [
        dict(id='t_run', title='Reel du matin — test', status='running', assignee='gpt5', tenant='arpagona',
             created_at=maintenant - 600, started_at=maintenant - 60, current_run_id=7, worker_pid=4321,
             last_heartbeat_at=maintenant - 5, model_override='deepseek-v4.1-flash'),
        dict(id='t_ready', title='Attend', status='ready', assignee='gpt5', tenant='arpagona', created_at=maintenant - 300),
        dict(id='t_done', title='Livré', status='done', assignee='gpt5', tenant='arpagona',
             created_at=maintenant - 900, completed_at=maintenant - 100, result='ok'),
    ], events=[('t_run', 7, 'claimed', '{}', maintenant - 60), ('t_run', 7, 'commented', '{}', maintenant - 20),
               ('t_done', None, 'completed', None, maintenant - 100)],
        runs=[(7, 't_run', 'gpt5', 'running', 4321, maintenant - 60, maintenant - 5, None)])
    try:
        os_pid = __import__('os').getpid()
        con = sqlite3.connect(cfg.boards['gona'])
        con.execute('update tasks set worker_pid=? where id=?', (os_pid, 't_run'))
        con.execute("update task_runs set worker_pid=? where id=7", (os_pid,))
        con.commit()
        con.close()
        reg = ap.Registre(cfg, 'gona')
        cmds = reel.ReelCommandes(cfg)
        s = reel.snapshot_reel(reg, cmds, 'gona', now=maintenant)
        assert s['ok'] and s['monde'] == 'reel' and not s['demo']
        par_id = {t['id']: t for t in s['taches']}
        assert par_id['t_run']['zone'] == 'production'
        assert par_id['t_ready']['zone'] == 'reception'
        assert 't_done' in par_id and par_id['t_done']['zone'] == 'termine'
        assert len(s['agents']) == 1 and s['agents'][0]['tache'] == 'gona/t_run'
        assert s['info']['vedette'] == 'gona/t_run', 'la tâche Reel réelle doit être mise en avant'
        assert s['info']['compteurs']['termine_affiches'] <= 3
        # Garde-fous des commandes réelles : rien ne s'exécute sans les conditions requises.
        r = cmds.commander('valider', {'tache': 't_run'}, board='gona')
        assert r['ok'] is False and r.get('indisponible') is True
        r = cmds.commander('ordre', {'titre': 'Ordre test sans confirmation'}, board='gona')
        assert r['ok'] is False and r.get('confirmation_requise') is True
        r = cmds.commander('consigne', {'tache': 'pasunid', 'texte': 'x'}, board='gona')
        assert r['ok'] is False
    finally:
        pass


# -- Porte 5 : report réel, chat de banc, décisions relues -------------------------------------------
def test_demo_reporter_reprendre():
    d, h = demo_horloge()
    r = d.commander('ordre', {'titre': 'Ordre de fabrication — cale de montage'})
    assert r['ok'] and r['tache'] == 'demo/of-2'
    r = d.commander('reporter', {'tache': 'of-2'})
    assert r['ok'] and r['etat'] == 'reportee', r
    s = d.snapshot()
    t = [x for x in s['taches'] if x['id'] == 'of-2'][0]
    assert t['zone'] == 'reporte' and 'reprendre' in t['actions'] and 'reporter' not in t['actions']
    assert not d.commander('reporter', {'tache': 'of-2'})['ok'], 'un dossier déjà reporté ne se reporte pas deux fois'
    assert not d.commander('reporter', {'tache': 'of-1'})['ok'], 'le scénario principal ne se reporte pas'
    assert not d.commander('reporter', {'tache': 'inconnu'})['ok']
    r = d.commander('reprendre', {'tache': 'of-2'})
    assert r['ok'] and r['etat'] == 'reprise'
    t = [x for x in d.snapshot()['taches'] if x['id'] == 'of-2'][0]
    assert t['zone'] == 'reception' and 'reporter' in t['actions']
    assert not d.commander('reprendre', {'tache': 'of-2'})['ok'], 'pas de reprise hors Reporté'


def test_reel_report_et_reprise_relus():
    tmp = Path(tempfile.mkdtemp())
    maintenant = time.time()
    cfg = base_sql(tmp, [
        dict(id='t_aaaaaaa1', title='En file', status='ready', assignee='gpt5', tenant='arpagona',
             created_at=maintenant - 300),
        dict(id='t_bbbbbbb2', title='En cours', status='running', assignee='gpt5', tenant='arpagona',
             created_at=maintenant - 600, started_at=maintenant - 60, current_run_id=7, worker_pid=1,
             last_heartbeat_at=maintenant - 5),
        dict(id='t_ccccccc3', title='Livré', status='done', assignee='gpt5', tenant='arpagona',
             created_at=maintenant - 900, completed_at=maintenant - 100, result='ok'),
    ], events=[('t_aaaaaaa1', None, 'created', '{}', maintenant - 300)],
        runs=[(7, 't_bbbbbbb2', 'gpt5', 'running', 1, maintenant - 60, maintenant - 5, None)])
    con = sqlite3.connect(cfg.boards['gona'])
    con.execute('update tasks set worker_pid=? where id=?', (__import__('os').getpid(), 't_bbbbbbb2'))
    con.execute('update task_runs set worker_pid=? where id=7', (__import__('os').getpid(),))
    con.commit()
    con.close()
    cmds = reel.ReelCommandes(cfg)
    appels = []

    def faux_lancer(cmd, timeout=60):
        appels.append(list(cmd))
        op = next((x for x in ('schedule', 'unblock') if x in cmd), None)
        if not op:
            return 1, '', 'commande inattendue'
        tid = cmd[cmd.index(op) + 1]
        c = sqlite3.connect(cfg.boards['gona'])
        c.execute('update tasks set status=? where id=?', ('scheduled' if op == 'schedule' else 'ready', tid))
        c.commit()
        c.close()
        return 0, 'ok', ''

    cmds._lancer = faux_lancer
    r = cmds.reporter('gona', {'tache': 't_bbbbbbb2'})
    assert r['ok'] is False and 'worker' in r['erreur'].lower(), r
    r = cmds.reporter('gona', {'tache': 't_ccccccc3'})
    assert r['ok'] is False, 'une carte livrée ne se reporte pas'
    assert not appels, 'aucun CLI ne doit être lancé sur un refus'
    r = cmds.reporter('gona', {'tache': 't_aaaaaaa1'})
    assert r['ok'] and r['etat'] == 'reportee' and 'scheduled' in r['confirmation'], r
    assert appels and appels[-1][-2:] == ['t_aaaaaaa1', appels[-1][-1]], appels[-1]
    r = cmds.reporter('gona', {'tache': 't_aaaaaaa1'})
    assert r['ok'] is False and r['etat'] == 'non_executee', 'double report refusé'
    # la projection place la carte reportée dans Reporté avec l'action reprendre
    s = reel.snapshot_reel(ap.Registre(cfg, 'gona'), cmds, 'gona')
    t = [x for x in s['taches'] if x['id'] == 't_aaaaaaa1'][0]
    assert t['zone'] == 'reporte' and 'reprendre' in t['actions'], (t['zone'], t['actions'])
    r = cmds.reprendre('gona', {'tache': 't_aaaaaaa1'})
    assert r['ok'] and r['etat'] == 'reprise', r
    r = cmds.reprendre('gona', {'tache': 't_aaaaaaa1'})
    assert r['ok'] is False
    assert cmds.reporter('gona', {'tache': 'invalide'})['ok'] is False


class FauxPont:
    def __init__(self, canaux=None):
        self.appels = []
        self.fils = []
        self.reponse = None
        self.canaux = canaux if canaux is not None else [{'profile': 'gpt5', 'session': '20261230_130000_abcd'}]

    def appel(self, chemin, corps=None):
        self.appels.append((chemin, corps))
        if chemin == '/api/channels':
            return (200, {'channels': self.canaux}) if self.canaux is not None else (0, {'error': 'injoignable'})
        if chemin == '/api/chat':
            return 200, {'ok': True, 'session': corps['id'], 'state': 'queued'}
        return 404, {'error': 'chemin inconnu'}

    def fil(self, submission):
        self.fils.append(submission)
        return {'verifie': True, 'conv': 'c1', 'reponse': self.reponse}


def test_reel_chat_pont_de_conversation():
    tmp = Path(tempfile.mkdtemp())
    cfg = base_sql(tmp, [dict(id='t_aaaaaaa1', title='En file', status='ready', assignee='gpt5',
                              tenant='arpagona', created_at=1)])
    pont = FauxPont()
    cmds = reel.ReelCommandes(cfg, pont=pont)
    r = cmds.chat('gona', {'texte': 'Peux-tu confirmer le plan de coupe ?', 'tache': 't_aaaaaaa1',
                           'agent': 'reel-t_aaaaaaa1', 'agent_nom': 'gpt5 · t_aaaaaaa1'})  # client ancien : nommé par le profil
    assert r['ok'] and r['etat'] == 'deposee', r
    # le serveur recalcule le nom : libellé court du modèle, jamais le profil envoyé par un vieux client
    assert cmds.chats[-1]['agent_nom'] == 'DeepSeek', cmds.chats[-1]['agent_nom']
    assert re.fullmatch(r'imac-mc-atelier-[0-9a-f]{12}', r['submission']), r['submission']
    assert pont.appels[0][0] == '/api/channels' and pont.appels[1][0] == '/api/chat'
    corps = pont.appels[1][1]
    assert corps['id'] == '20261230_130000_abcd'
    assert corps['text'].startswith('[Banc L’Atelier — carte t_aaaaaaa1] Peux-tu confirmer'), corps['text']
    assert corps['submission_id'] == r['submission']
    # pas encore de réponse de l'agent
    e = cmds.chat_etat(r['submission'])
    assert e['ok'] and e['etat'] == 'en_attente' and e['reponse'] is None, e
    # l'agent répond dans le fil : la réponse revient telle quelle, sans nouvelle inférence du banc
    pont.reponse = {'text': 'reçu', 'at': '2026-12-30T13:00:05+01:00'}
    e = cmds.chat_etat(r['submission'])
    assert e['ok'] and e['etat'] == 'repondue' and e['reponse'] == 'reçu', e
    assert cmds.chats[-1]['reponse'] == 'reçu' and cmds.chats[-1]['etat'] == 'repondue'
    # garde-fous
    assert cmds.chat('gona', {'texte': ''})['ok'] is False
    assert cmds.chat_etat('pas-une-reference')['ok'] is False
    assert cmds.chat_etat('imac-mc-atelier-' + '0' * 12)['ok'] is True
    # pont sans session active : refus expliqué, rien d'inventé
    cmds2 = reel.ReelCommandes(cfg, pont=FauxPont(canaux=[]))
    r2 = cmds2.chat('gona', {'texte': 'test'})
    assert r2['ok'] is False and r2['etat'] == 'refusee' and 'indisponible' in r2['etat_label'], r2
    # pont réel sans jeton / fil illisible : dégradation propre, aucune exception
    pont_vide = reel.PontMissionControl(base='http://127.0.0.1:1', token_file=tmp / 'absent',
                                        db=tmp / 'absent.db')
    st, rep = pont_vide.appel('/api/channels')
    assert st == 0 and 'error' in rep
    assert pont_vide.fil('x')['verifie'] is False


def test_projection_decisions_sans_question():
    tmp = Path(tempfile.mkdtemp())
    cfg = base_sql(tmp, [dict(id='t_10a70ef9', title='Carte', status='running', assignee='gpt5',
                              tenant='arpagona', created_at=1)])
    qcm = cfg.qcm_dir
    (qcm / 'sets').mkdir(parents=True, exist_ok=True)
    (qcm / 'liens.json').write_text(json.dumps({
        'carte:t_10a70ef9:q82af99d4df': {'cle': 'carte:t_10a70ef9:q82af99d4df', 'lot': 'atoi-10a70ef9-9a0890f8',
                                         'carte': 't_10a70ef9', 'etat': 'ferme',
                                         'question': 'QUESTION PRIVEE QUI NE DOIT JAMAIS FUIR ?'},
    }), encoding='utf-8')
    (qcm / 'sets' / 'atoi-10a70ef9-9a0890f8.json').write_text(json.dumps({
        'id': 'atoi-10a70ef9-9a0890f8', 'items': [{'id': 'q1', 'question': 'QUESTION PRIVEE ?', 'choices': [
            {'id': 'oui', 'label': 'Valider la boucle minimale'}, {'id': 'non', 'label': 'Demander une correction'}]}],
    }), encoding='utf-8')
    (qcm / 'answers.jsonl').write_text(json.dumps({
        'ts': '2026-12-30T12:52:09', 'set': 'atoi-10a70ef9-9a0890f8', 'item': 'q1', 'choice': 'oui',
        'other': None, 'source': 'mission-control'}) + '\n', encoding='utf-8')
    d = ap.decisions_atoi(cfg)
    assert list(d) == ['t_10a70ef9'], d
    entree = d['t_10a70ef9'][-1]
    assert entree['label'] == 'Valider la boucle minimale' and entree['choix'] == 'oui'
    assert entree['at'].startswith('2026-12-30T12:52:09')
    brut = json.dumps(d, ensure_ascii=False)
    assert 'QUESTION' not in brut, 'le texte de la question ne doit jamais sortir de À toi'


def test_nom_worker_modele_override():
    """model_override qwen3.8-27b-exl3 : le worker s'appelle par son modèle, jamais par son profil."""
    tmp = Path(tempfile.mkdtemp())
    maintenant = time.time()
    cfg = base_sql(tmp, [
        dict(id='t_qwen001', title='Carte Qwen', status='running', assignee='gpt5', tenant='arpagona',
             created_at=maintenant - 600, started_at=maintenant - 60, current_run_id=7, worker_pid=4321,
             last_heartbeat_at=maintenant - 5, model_override='qwen3.8-27b-exl3',
             provider_override='custom:b70-exl3'),
    ], events=[('t_qwen001', 7, 'claimed', '{}', maintenant - 60)],
        runs=[(7, 't_qwen001', 'gpt5', 'running', 4321, maintenant - 60, maintenant - 5, None)])
    import os
    con = sqlite3.connect(cfg.boards['gona'])
    con.execute('update tasks set worker_pid=? where id=?', (os.getpid(), 't_qwen001'))
    con.execute('update task_runs set worker_pid=? where id=7', (os.getpid(),))
    con.commit()
    con.close()
    reg = ap.Registre(cfg, 'gona')
    s = reel.snapshot_reel(reg, reel.ReelCommandes(cfg), 'gona', now=maintenant)
    assert len(s['agents']) == 1, s['agents']
    a = s['agents'][0]
    assert a['id'] == 'reel-t_qwen001' and a['tache'] == 'gona/t_qwen001', a
    assert a['nom'] == 'Qwen', a['nom']
    assert a['role'] == 'worker Hermes', a['role']
    assert a['modele'] == 'Qwen' and a['modele_id'] == 'qwen3.8-27b-exl3', a
    assert a['modele_source'] == 'epingle'
    assert '·' not in a['nom'] and 't_qwen001' not in a['nom'], 'ni id de carte ni suffixe dans le nom : %r' % a['nom']
    t = [x for x in s['taches'] if x['id'] == 't_qwen001'][0]
    assert t['modele'] == 'Qwen', t['modele']


def test_nom_worker_defaut_politique_sans_override():
    """model_override NULL : modèle effectif = défaut des cartes (worker_policy.choose(None))."""
    tmp = Path(tempfile.mkdtemp())
    maintenant = time.time()
    cfg = base_sql(tmp, [
        dict(id='t_def0017', title='Carte par défaut', status='running', assignee='gpt5', tenant='arpagona',
             created_at=maintenant - 600, started_at=maintenant - 60, current_run_id=9, worker_pid=4321,
             last_heartbeat_at=maintenant - 5),
        dict(id='t_astra09', title='Carte Astra', status='running', assignee='gpt5', tenant='arpagona',
             created_at=maintenant - 600, started_at=maintenant - 60, current_run_id=10, worker_pid=4321,
             last_heartbeat_at=maintenant - 5, model_override='gpt-6.3-astra', provider_override='openai-codex'),
    ], events=[('t_def0017', 9, 'claimed', '{}', maintenant - 60), ('t_astra09', 10, 'claimed', '{}', maintenant - 60)],
        runs=[(9, 't_def0017', 'gpt5', 'running', 4321, maintenant - 60, maintenant - 5, None),
              (10, 't_astra09', 'gpt5', 'running', 4321, maintenant - 60, maintenant - 5, None)])
    import os
    con = sqlite3.connect(cfg.boards['gona'])
    con.execute('update tasks set worker_pid=?', (os.getpid(),))
    con.execute('update task_runs set worker_pid=?', (os.getpid(),))
    con.commit()
    con.close()
    reg = ap.Registre(cfg, 'gona')
    s = reel.snapshot_reel(reg, reel.ReelCommandes(cfg), 'gona', now=maintenant)
    par_tache = {a['tache']: a for a in s['agents']}
    defaut = par_tache['gona/t_def0017']
    assert defaut['nom'] == 'DeepSeek', defaut['nom']
    assert defaut['role'] == 'worker Hermes', defaut['role']
    assert defaut['modele'] == 'DeepSeek' and defaut['modele_id'] == 'deepseek-v4.1-flash', defaut
    assert defaut['modele_source'] == 'defaut'
    astra = par_tache['gona/t_astra09']
    assert astra['nom'] == 'Astra', astra['nom']
    assert astra['modele_source'] == 'epingle' and astra['modele_id'] == 'gpt-6.3-astra', astra


def test_aucun_profil_comme_nom_de_worker():
    """Le profil gpt5 n'apparaît jamais dans le nom ou le rôle d'un worker (règle Thibaud 30/12/2026)."""
    tmp = Path(tempfile.mkdtemp())
    maintenant = time.time()
    cfg = base_sql(tmp, [
        dict(id='t_nomprof', title='Carte', status='running', assignee='gpt5', tenant='arpagona',
             created_at=maintenant - 600, started_at=maintenant - 60, current_run_id=3, worker_pid=1,
             last_heartbeat_at=maintenant - 5),
    ], events=[('t_nomprof', 3, 'claimed', '{}', maintenant - 60)],
        runs=[(3, 't_nomprof', 'gpt5', 'running', 1, maintenant - 60, maintenant - 5, None)])
    import os
    con = sqlite3.connect(cfg.boards['gona'])
    con.execute('update tasks set worker_pid=?', (os.getpid(),))
    con.execute('update task_runs set worker_pid=?', (os.getpid(),))
    con.commit()
    con.close()
    reg = ap.Registre(cfg, 'gona')
    s = reel.snapshot_reel(reg, reel.ReelCommandes(cfg), 'gona', now=maintenant)
    assert s['agents']
    for a in s['agents']:
        assert 'gpt5' not in a['nom'].lower(), 'le profil ne doit pas nommer le worker : %r' % a['nom']
        assert 'profil' not in a['role'].lower(), 'le rôle nomme le modèle, pas le profil : %r' % a['role']
        assert 'gpt5' not in a['role'].lower(), a['role']
    src = (RACINE / 'atelier_reel.py').read_text(encoding='utf-8')
    assert "'nom': '%s · %s' % (profil" not in src, 'construction du nom par le profil encore présente'
    assert "'worker Hermes · profil '" not in src, 'rôle encore construit sur le profil'
    # la démo aussi : des noms de modèles lisibles, jamais de profil
    d = monde.MondeDemo()
    for a in d.snapshot()['agents']:
        assert 'gpt5' not in a['nom'].lower(), a['nom']
        assert a['nom'] == a['modele'], a


def test_libelles_modeles_table_et_repli():
    """Table centrale : libellés lisibles, repli id brut, inconnu sans devinette."""
    import atelier_modeles as am
    assert am.libelle('deepseek-v4.1-flash') == 'DeepSeek'
    assert am.libelle('deepseek/deepseek-v4.1-flash-1017') == 'DeepSeek'
    assert am.libelle('gpt-6.3-astra') == 'Astra'
    assert am.libelle('gpt-6-astra') == 'Astra'
    assert am.libelle('claude-opus-5-6') == 'Opus'
    assert am.libelle('qwen3.8-27b-exl3') == 'Qwen'
    assert am.libelle('gpt-6.1-terra') == 'Terra'
    for ident in am.LIBELLES:
        court = am.libelle(ident)
        assert not any(c.isdigit() for c in court), 'aucun numéro de version dans le libellé : %r' % court
    assert am.libelle('modele-bidon-42') == 'modele-bidon-42', 'id inconnu = id brut'
    assert am.libelle(None) == 'modèle inconnu' and am.libelle('') == 'modèle inconnu'
    assert am.effectif(None) == ('deepseek-v4.1-flash', 'opencode-go', 'defaut')
    assert am.effectif('claude-opus-5-6', 'claude-subscription-directsdk-experimental') == (
        'claude-opus-5-6', 'claude-subscription-directsdk-experimental', 'epingle')
    assert am.nom_worker('qwen3.8-27b-exl3', 't_b7b07b5e') == 'Qwen', 'nom = libellé court seul, sans id de carte'
    assert am.nom_worker('gpt-6.3-astra') == 'Astra', 'signature conservée sans carte_id'
    assert am.role_worker('gpt-6.3-astra') == 'worker Hermes', 'pas de doublon du modèle dans le rôle'
    assert 'gpt5' not in am.nom_worker('deepseek-v4.1-flash', 't_b7b07b5e').lower()
    src = (RACINE / 'web' / 'atelier.js').read_text(encoding='utf-8')
    assert "porte ' + porte.id" not in src, 'le nom du worker ne recompose plus un id de carte'
    assert 'a.modele + (a.modele_id' not in src, 'le numéro de version (modele_id) ne s’affiche plus'


if __name__ == '__main__':
    import inspect
    import traceback
    ok = echecs = 0
    for nom, fn in sorted(globals().items()):
        if nom.startswith('test_') and callable(fn) and len(inspect.signature(fn).parameters) == 0:
            try:
                fn()
                print('OK  ', nom)
                ok += 1
            except Exception:
                print('FAIL', nom)
                traceback.print_exc()
                echecs += 1
    print('%d test(s) réussi(s), %d échec(s)' % (ok, echecs))
    sys.exit(1 if echecs else 0)
