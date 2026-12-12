"""QCM « À toi » : le travail laissé à Thibaud arrive en petites questions cliquables.

Un lot (« set ») est un fichier JSON posé par GONA dans `<profil>/refonte/qcm/sets/*.json` :

    {"id": "emploi-2026-12-12", "titre": "Recherche d'emploi", "card": "t_489d47b9", "board": "gona",
     "hook": ["/chemin/python", "/chemin/apply_answers.py"],        # facultatif : relancé après chaque réponse
     "items": [{"id": "q09-mail", "ordre": 10, "question": "…", "duree": "10 s",
                "choices": [{"id": "a", "label": "…", "reco": true},
                            {"id": "autre", "label": "Autre…", "other": true},
                            {"id": "prudent", "label": "Je ne sais pas : valeur prudente"}], …}]}

Seuls `id`, `ordre`, `question`, `duree`, `aide` et les choix (`id`, `label`, `reco`, `other`, `hint`) sont exposés à l'interface.
Le reste de l'item (effets sur les documents) n'est lu que par le hook.

Une réponse : (1) s'ajoute à `answers.jsonl` et à `refonte/loop/decisions.jsonl` (type `qcm`), (2) laisse un commentaire
sur la carte Kanban d'origine, (3) lance le hook en arrière-plan (sérialisé par verrou ; il relit toutes les réponses,
donc plusieurs lancements rapprochés restent corrects). Aucun envoi à un tiers. Bibliothèque standard seulement.
"""
import fcntl
import json
import os
import re
import subprocess
import time
from pathlib import Path

import config

PROFILE = Path(os.environ.get('GONA_PROFILE', str(config.PROFILE)))
QCM_DIR = Path(os.environ.get('GONA_QCM_DIR', str(PROFILE / 'refonte/qcm')))
DECISIONS = Path(os.environ.get('GONA_QCM_DECISIONS', str(PROFILE / 'refonte/loop/decisions.jsonl')))
MAX_AUTRE = 120
ID_RE = re.compile(r'[a-z0-9][a-z0-9_.-]{0,63}')
CARD_RE = re.compile(r't_[0-9a-f]{8}')


class QcmError(ValueError):
    pass


def _sets():
    out = []
    for p in sorted((QCM_DIR / 'sets').glob('*.json')):
        try:
            s = json.loads(p.read_text(encoding='utf-8'))
            if ID_RE.fullmatch(str(s.get('id', ''))) and isinstance(s.get('items'), list):
                out.append(s)
        except (OSError, ValueError):
            continue
    return out


def _answers():
    """Dernière réponse par (lot, item)."""
    res = {}
    f = QCM_DIR / 'answers.jsonl'
    if f.exists():
        for line in f.read_text(encoding='utf-8').splitlines():
            try:
                r = json.loads(line)
                res[(r['set'], r['item'])] = r
            except (ValueError, KeyError):
                continue
    return res


def _public_choice(c):
    return {'id': c['id'], 'label': c['label'], 'reco': bool(c.get('reco')), 'other': bool(c.get('other')), 'hint': c.get('hint', '')}


def _etat_hook(set_id):
    try:
        return json.loads((QCM_DIR / ('hook-%s.json' % set_id)).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def snapshot():
    """Questions en attente (ordre du lot, puis `ordre`) et compteurs par lot."""
    done = _answers()
    items, lots = [], []
    for s in _sets():
        its = sorted((i for i in s['items'] if isinstance(i, dict) and ID_RE.fullmatch(str(i.get('id', '')))),
                     key=lambda i: (i.get('ordre', 0), i['id']))
        reste = [i for i in its if (s['id'], i['id']) not in done]
        lots.append({'id': s['id'], 'titre': s.get('titre', s['id']), 'card': s.get('card'),
                     'total': len(its), 'repondues': len(its) - len(reste), 'maj': _etat_hook(s['id'])})
        for i in reste:
            items.append({'set': s['id'], 'id': i['id'], 'ordre': i.get('ordre', 0), 'titre': s.get('titre', s['id']),
                          'card': s.get('card'), 'question': i['question'], 'aide': i.get('aide', ''),
                          'duree': i.get('duree', '20 s'), 'num': i.get('num', ''),
                          'choices': [_public_choice(c) for c in i['choices']],
                          'position': its.index(i) + 1, 'total': len(its)})
    return {'items': items, 'lots': lots}


def _cli(*args):
    cmd = [config.HERMES_CLI, '-p', config.PROFILE_NAME, 'kanban'] + list(args)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=25)
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout)[-200:])


def _lancer_hook(s):
    hook = s.get('hook')
    if not (isinstance(hook, list) and hook and all(isinstance(x, str) for x in hook)):
        return False
    log = QCM_DIR / ('hook-%s.log' % s['id'])
    with open(log, 'ab') as lf:
        subprocess.Popen(hook, stdout=lf, stderr=lf, stdin=subprocess.DEVNULL, start_new_session=True, cwd=str(QCM_DIR))
    return True


def answer(set_id, item_id, choice_id, other=None, comment=True, run_hook=True):
    if not (ID_RE.fullmatch(str(set_id)) and ID_RE.fullmatch(str(item_id)) and ID_RE.fullmatch(str(choice_id))):
        raise QcmError('Réponse invalide')
    QCM_DIR.mkdir(parents=True, exist_ok=True)
    with open(QCM_DIR / '.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        s = next((x for x in _sets() if x['id'] == set_id), None)
        it = next((i for i in (s or {}).get('items', []) if isinstance(i, dict) and i.get('id') == item_id), None)
        if not s or not it:
            raise QcmError('Question inconnue')
        ch = next((c for c in it['choices'] if c['id'] == choice_id), None)
        if not ch:
            raise QcmError('Choix inconnu')
        txt = None
        if ch.get('other'):
            txt = ' '.join(str(other or '').split())
            if not txt:
                raise QcmError('Écris ta réponse (120 caractères max)')
            if len(txt) > MAX_AUTRE or '[' in txt or ']' in txt:
                raise QcmError('Réponse trop longue ou avec crochets')
            if it.get('other_re') and not re.fullmatch(it['other_re'], txt):
                raise QcmError(str(it.get('other_err') or 'Format de réponse invalide')[:120])
        prev = _answers().get((set_id, item_id))
        rec = {'ts': time.strftime('%Y-%m-%dT%H:%M:%S'), 'set': set_id, 'item': item_id, 'choice': choice_id,
               'other': txt, 'source': 'mission-control'}
        with (QCM_DIR / 'answers.jsonl').open('a', encoding='utf-8') as f:
            f.write(json.dumps(rec, ensure_ascii=False) + '\n'); f.flush(); os.fsync(f.fileno())
        try:
            DECISIONS.parent.mkdir(parents=True, exist_ok=True)
            with DECISIONS.open('a', encoding='utf-8') as f:
                f.write(json.dumps(dict(rec, type='qcm', card=s.get('card'), question=it['question'], label=ch['label']),
                                   ensure_ascii=False) + '\n')
        except OSError:
            pass
        card = s.get('card')
        note = None
        if comment and card and CARD_RE.fullmatch(str(card)):
            board = s.get('board') or 'default'
            try:
                _cli('--board', board, 'comment', card, '--author', 'thibaud',
                     'QCM À toi — %s : %s%s' % (it['question'][:140], ch['label'], (' → ' + txt) if txt else ''))
            except Exception as e:   # la réponse reste enregistrée ; le commentaire est un double
                note = 'commentaire non posé : %s' % str(e)[:120]
        lance = _lancer_hook(s) if run_hook else False
    return {'ok': True, 'set': set_id, 'item': item_id, 'choice': choice_id, 'replaced': bool(prev),
            'hook': lance, 'note': note, 'restant': sum(1 for x in snapshot()['items'] if x['set'] == set_id)}
