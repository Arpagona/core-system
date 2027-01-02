"""Décisions d'un compte rendu : répondre DANS la fiche, sans réexécuter la carte terminée.

Un compte rendu de carte peut se terminer par une section de questions (« ❓ Décisions », « ## Décision »,
« DÉCISIONS (oui/non) »…). Ce module :

1. détecte ces questions dans le texte du rapport (`parse`) — strict : une question n'existe que sous un titre de
   décision reconnu et seulement si la ligne contient un « ? » (ou « oui/non ») ; aucune phrase d'un autre
   passage n'est jamais prise pour une décision, et un rapport texte sans titre reste un rapport texte ;
2. enregistre la réponse (Oui, Non ou texte libre) côté serveur, par carte (`<profil>/refonte/reponses/<carte>.json`),
   donc identique sur tous les appareils ; une réponse est idempotente et corrigeable ;
3. la transmet au bon dossier : commentaire de Thibaud sur la carte d'origine (jamais de reprise ni de nouvelle
   exécution) + ligne `report-decision` dans `refonte/loop/decisions.jsonl` (lue par la boucle GONA) ;
4. dédoublonne avec « À toi » : une question déjà tranchée là (decisions.jsonl) s'affiche répondue ; une question
   encore ouverte dans un lot QCM de la même carte est routée vers ce lot (une seule réponse, un seul endroit).

Bibliothèque standard seulement. L'effet externe (CLI Kanban) est injecté : testable sans Hermes.
"""
import fcntl
import hashlib
import json
import os
import re
import time
import unicodedata
from pathlib import Path

MAX_ITEMS = 8
MAX_Q = 400
MAX_TEXT = 2000
TASK_RE = re.compile(r't_[0-9a-f]{8,32}')
KEY_RE = re.compile(r'[0-9a-f]{10}')
CHOICES = ('oui', 'non', 'libre')
WH = ('quel', 'quelle', 'quels', 'quelles', 'combien', 'comment', 'pourquoi', 'où', 'quand', 'qui', 'que', 'quoi',
      'lequel', 'laquelle', 'lesquels', 'lesquelles', 'qu')
STOP_LINE = re.compile(r'^(annexes?|limites?|contr[ôo]le|prochaine?s?|preuves?|livrables?|sources?|chemins?)\b', re.I)
HEAD_WORD = re.compile(r'^(d[ée]cisions?|questions?)\b', re.I)
RECO = re.compile(r'(?:recommand\w*|reco)\b[^a-zA-Zéèêàù]{0,8}(oui|non)\b', re.I)
BULLET = re.compile(r'^\s*(?:[-*•]+\s+|\d{1,2}[.)]\s+)')
CHOICE_LINE = re.compile(r'^\s*(?:[-*•–—]+\s+)?(?:\*\*|__)?\s*(oui|non)\s*(?:\*\*|__)?\s*[:—–-]\s*(.+)$', re.I)
RECO_LINE = re.compile(r'^\s*(?:[-*•–—]+\s+)?(?:\*\*|__)?\s*(?:recommand\w*|reco)\s*(?:\*\*|__)?\s*[:—–-]\s*(oui|non)\b\s*[:—–-]?\s*(.*)$', re.I)


class DecisionError(ValueError):
    pass


def _plain(s):
    s = re.sub(r'(\*\*|__|`)', '', s or '')
    return re.sub(r'\s+', ' ', s).strip()


def _norm(s):
    s = unicodedata.normalize('NFD', _plain(s).lower())
    return re.sub(r'[^a-z0-9 ]+', ' ', ''.join(ch for ch in s if unicodedata.category(ch) != 'Mn'))


def _tokens(s):
    s = re.sub(r'\([^)]*\)', ' ', _plain(s))   # « (recommandé : oui) » ne distingue pas deux questions
    return {t for t in _norm(s).split() if len(t) >= 3}


def similar(a, b):
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / min(len(ta), len(tb))


def key_of(question):
    return hashlib.sha1(_norm(re.sub(r'\([^)]*\)', ' ', question)).encode()).hexdigest()[:10]


def _heading(line):
    """(est_titre, reste_après_titre, reco_du_titre). Un titre est ❓, un # , un gras seul ou une ligne en capitales."""
    raw = line.strip()
    if not raw:
        return False, '', None
    s = raw
    marked = False
    if s.startswith('#'):
        s, marked = s.lstrip('#').strip(), True
    if s.startswith(('**', '__')):
        marked = True
    s2 = _plain(s)
    q = s2.startswith('❓')
    if q:
        s2 = s2.lstrip('❓').strip()
    caps = len(re.sub(r'[^A-Za-zÀ-ÿ]', '', s2.split(':')[0].split('(')[0])) >= 5 and s2.split(':')[0].split('(')[0].strip().isupper()
    if not (q or marked or caps):
        return False, '', None
    if not (q or HEAD_WORD.match(s2)):
        return False, '', None
    reco = RECO.search(s2)
    return True, s2, (reco.group(1).lower() if reco else None)


def _is_stop(line):
    raw = line.strip()
    if not raw:
        return False
    if BULLET.match(raw):
        return False
    if _heading(raw)[0] or raw.startswith('#') or STOP_LINE.match(_plain(raw)):
        return True
    return False


def _clean_item(text):
    t = _plain(BULLET.sub('', text, count=1))
    return t


def _question_of(text):
    """Question tenue dans une ligne : jusqu'au dernier « ? » ; sinon une ligne « oui/non » explicite."""
    t = _clean_item(text)
    t = re.sub(r'^aucune?\b[^.?!]*[.!]\s*', '', t, flags=re.I)   # « Décision : aucune bloquante. Veux-tu … ? »
    if '?' in t:
        i = t.rindex('?')
        q, tail = t[:i + 1], t[i + 1:].strip()
        if len(q) > 160:   # contexte long : la dernière phrase est la question
            parts = [x for x in re.split(r'(?<=[.!?])\s+', q) if x.strip()]
            q = parts[-1] if len(parts[-1]) >= 12 else ' '.join(parts[-2:])
        q = q[-MAX_Q:].strip()
        return q[:1].upper() + q[1:], tail
    if re.search(r'\boui(?:\s+ou\s+non|/non)\b', t, re.I) and 8 <= len(t) <= MAX_Q:
        return t, ''
    return None, ''


def _closed(q):
    first = _norm(q).split()
    if re.search(r'\boui(?:\s+ou\s+non|/non)\b', q, re.I):
        return True
    if re.search(r'\bou\b', q, re.I):   # « A ou B ? » : un choix, pas un oui/non
        return False
    return not (first and first[0] in WH)


def parse(content):
    """Décisions détectées dans un rapport texte : [{n, key, question, closed, reco, note}]. Vide si aucune."""
    if not isinstance(content, str) or not content.strip():
        return []
    lines, out, fence = content.splitlines(), [], False
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.strip().startswith('```'):
            fence = not fence
        if fence:
            i += 1
            continue
        ok, rest, hreco = _heading(line)
        if not ok:
            i += 1
            continue
        found, scanned, blank = [], 0, 0
        # texte laissé sur la ligne de titre : « ❓ Décision : veux-tu … ? » ou « ❓ Feu vert pour ce test ? »
        inline = rest
        m = re.match(r'^(?:d[ée]cisions?|questions?)[^:?]*:\s*(.*)$', inline, re.I)
        if m:
            inline = m.group(1)
        elif HEAD_WORD.match(inline):
            inline = ''
        if inline:
            q, tail = _question_of(inline)
            if q:
                found.append({'q': q, 'whole': inline, 'choices': [], 'reco': None, 'reco_text': ''})
        j = i + 1
        while j < len(lines) and scanned < 18:
            cur = lines[j]
            if not cur.strip():
                blank += 1
                if blank > 1 and found:
                    break
                j += 1
                scanned += 1
                continue
            if _is_stop(cur):
                break
            if cur.strip().startswith('|') or cur.strip().startswith('```'):
                break
            blank = 0
            q, tail = _question_of(cur)
            if q:
                found.append({'q': q, 'whole': _clean_item(cur), 'choices': [], 'reco': None, 'reco_text': ''})
            elif found:
                rc = RECO_LINE.match(cur)      # « Recommandation : oui » : suit la question, ne la coupe pas
                ch = None if rc else CHOICE_LINE.match(cur)
                if rc:
                    found[-1]['reco'] = rc.group(1).lower()
                    found[-1]['reco_text'] = _plain(rc.group(2))[:200]
                elif ch:
                    found[-1]['choices'].append({'id': ch.group(1).lower(), 'label': ch.group(1).capitalize(),
                                                 'detail': _plain(ch.group(2))[:200]})
                elif not BULLET.match(cur) and len(cur) > 120:
                    break
            j += 1
            scanned += 1
        for f in found:
            r = RECO.search(f['whole']) or None
            out.append({'question': f['q'], 'reco': (r.group(1).lower() if r else None) or f['reco'] or hreco,
                        'whole': f['whole'], 'choices': f['choices'], 'reco_text': f['reco_text']})
        i = max(j, i + 1)
    items, seen = [], set()
    for d in out:
        k = key_of(d['question'])
        if k in seen:
            continue
        seen.add(k)
        note = d['whole'][len(d['question']):].strip() if d['whole'].startswith(d['question']) else ''
        item = {'n': len(items) + 1, 'key': k, 'question': d['question'], 'closed': _closed(d['question']),
                'reco': d['reco'] if _closed(d['question']) else None, 'note': note[:200]}
        if d.get('choices') and item['closed']:
            item['choices'] = d['choices']
        if d.get('reco_text'):
            item['reco_text'] = d['reco_text']
        items.append(item)
        if len(items) >= MAX_ITEMS:
            break
    return items


# -- stockage ---------------------------------------------------------------------------------------------------
class Store:
    """Réponses par carte, côté serveur (partagées par tous les appareils). Écriture atomique sous verrou."""

    def __init__(self, root):
        self.root = Path(root)

    def _path(self, task):
        if not TASK_RE.fullmatch(str(task)):
            raise DecisionError('Carte invalide')
        return self.root / (task + '.json')

    def load(self, task):
        try:
            d = json.loads(self._path(task).read_text(encoding='utf-8'))
            if isinstance(d, dict):
                d.setdefault('answers', {})
                d.setdefault('notes', [])
                return d
        except (OSError, ValueError):
            pass
        return {'task': task, 'answers': {}, 'notes': []}

    def update(self, task, fn):
        self.root.mkdir(parents=True, exist_ok=True)
        with open(self.root / '.lock', 'w') as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            d = self.load(task)
            r = fn(d)
            tmp = self._path(task).with_suffix('.tmp')
            with tmp.open('w', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self._path(task))
            return r


def answered_questions(store):
    """Questions déjà tranchées dans une fiche (toutes cartes) : sert à ne pas les redemander dans « À toi »."""
    out = []
    try:
        for p in sorted(store.root.glob('t_*.json')):
            try:
                d = json.loads(p.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            out += [a['question'] for a in (d.get('answers') or {}).values() if isinstance(a, dict) and a.get('question')]
    except OSError:
        pass
    return out


def _label(choice, text):
    return {'oui': 'Oui', 'non': 'Non'}.get(choice) or ('Réponse libre : ' + (text or ''))


def _choice_for(qitem, want):
    """Choix d'un lot QCM correspondant à oui / non / texte libre (id ou libellé), sinon None."""
    for c in qitem.get('choices') or []:
        lab = _norm(c.get('label', ''))
        if want == 'libre' and c.get('other'):
            return c['id']
        if want in ('oui', 'non') and not c.get('other') and (c.get('id') == want or lab == want or lab.startswith(want + ' ')):
            return c['id']
    return None


def from_question(q, n=1):
    """Question rédigée en clair (fiche de présentation, ancien compte rendu) → item de décision répondable."""
    if not isinstance(q, dict):
        return None
    text = _plain(q.get('text') or '')[:MAX_Q].strip()
    if not text:
        return None
    if '?' not in text and not re.search(r'\boui(?:/non|\s+ou\s+non)\b', text, re.I):
        text = text.rstrip(' .;:') + ' ?'
    choices = [{'id': c['id'], 'label': _plain(c.get('label') or c['id'].capitalize())[:40],
                'detail': _plain(c.get('detail') or '')[:200]}
               for c in (q.get('choices') or []) if isinstance(c, dict) and c.get('id') in ('oui', 'non')]
    reco = q.get('reco') if q.get('reco') in ('oui', 'non') else None
    item = {'n': n, 'key': key_of(text), 'question': text, 'closed': _closed(text), 'reco': reco if _closed(text) else None,
            'note': '', 'source': 'en_clair'}
    if choices and item['closed']:
        item['choices'] = choices
    if q.get('reco_text'):
        item['reco_text'] = _plain(q.get('reco_text'))[:200]
    return item


def build(task, content, store, elsewhere=(), pending=(), extra=()):
    """Vue publique des décisions : réponses enregistrées, déjà tranchées dans À toi, ou encore ouvertes."""
    items = parse(content)
    known = {i['key'] for i in items}
    for e in extra or ():
        if isinstance(e, dict) and e.get('key') and e.get('question') and e['key'] not in known:
            known.add(e['key'])
            items.append(dict(e, n=len(items) + 1))
    if not items:
        return None
    saved = store.load(task)
    used_e, used_p = set(), set()
    out = []
    for it in items:
        d = dict(it)
        a = saved['answers'].get(it['key'])
        d['answer'] = ({'choice': a['choice'], 'text': a.get('text') or '', 'ts': a['ts'], 'source': a.get('source', 'fiche'),
                        'label': _label(a['choice'], a.get('text'))} if a else None)
        d['where'] = None
        if not a:
            best = max(((similar(it['question'], e['question']), n, e) for n, e in enumerate(elsewhere) if n not in used_e),
                       key=lambda x: x[0], default=None)
            if best and best[0] >= 0.6:
                used_e.add(best[1])
                e = best[2]
                d['answer'] = {'choice': 'oui' if _norm(e.get('label', '')).startswith('oui') else 'non' if _norm(e.get('label', '')).startswith('non') else 'libre',
                               'text': '' if _norm(e.get('label', '')).split()[:1] in (['oui'], ['non']) else e.get('label', ''),
                               'ts': e.get('ts', ''), 'source': 'a-toi', 'label': e.get('label') or 'Répondu dans À toi'}
            else:
                pb = max(((similar(it['question'], p['question']), n, p) for n, p in enumerate(pending) if n not in used_p),
                         key=lambda x: x[0], default=None)
                if pb and pb[0] >= 0.6:
                    used_p.add(pb[1])
                    d['where'] = {'set': pb[2]['set'], 'item': pb[2]['id'], 'titre': pb[2].get('titre', '')}
        out.append(d)
    return {'items': out, 'open': sum(1 for d in out if not d['answer']), 'notes': saved['notes'][-10:]}


def answer(task, board, content, key, choice, text, store, comment, journal, pending=(), qcm_answer=None, board_cb=None,
           title='', extra=()):
    """Enregistre une réponse. `comment(board, task, texte)` et `journal(rec)` sont les effets (injectés).

    L'effet (commentaire ou réponse du lot À toi) passe AVANT l'écriture du store : en cas d'échec rien n'est mémorisé.
    Une même réponse rejouée est un doublon sans effet ; une réponse différente la remplace (nouveau commentaire).
    """
    if not TASK_RE.fullmatch(str(task)) or not KEY_RE.fullmatch(str(key)) or choice not in CHOICES:
        raise DecisionError('Réponse invalide')
    text = ' '.join(str(text or '').split())
    if choice == 'libre':
        if not text:
            raise DecisionError('Écris ta réponse.')
    elif text:
        text = ''
    if len(text) > MAX_TEXT:
        raise DecisionError('Réponse trop longue (%d caractères max).' % MAX_TEXT)
    item = next((d for d in list(parse(content)) + list(extra or ()) if d['key'] == key), None)
    if item is None:
        raise DecisionError('Cette décision n’existe plus dans le compte rendu. Relis la fiche.')
    if choice in ('oui', 'non') and not item['closed']:
        raise DecisionError('Question ouverte : réponds avec ta propre phrase.')
    prev = store.load(task)['answers'].get(key)
    if prev and prev['choice'] == choice and (prev.get('text') or '') == text:
        return {'ok': True, 'duplicate': True, 'label': _label(choice, text), 'ack': 'Déjà enregistré : ' + _label(choice, text)}
    routed = None
    match = None if not qcm_answer else max(((similar(item['question'], p['question']), p) for p in pending), key=lambda x: x[0], default=None)
    if match and match[0] >= 0.6 and qcm_answer is not None:
        cid = _choice_for(match[1], choice)
        if cid:
            routed = (match[1]['set'], match[1]['id'], cid)
    label = _label(choice, text)
    if routed and qcm_answer is not None:
        qcm_answer(routed[0], routed[1], routed[2], text[:120] if choice == 'libre' else None)
    else:
        marker = '[Décision #%s]' % key
        body = 'Réponse de Thibaud (compte rendu, Mission Control) — décision %d : %s → %s%s' % (
            item['n'], item['question'][:240], label.upper() if choice != 'libre' else label,
            ('\n(remplace : %s)' % _label(prev['choice'], prev.get('text'))) if prev else '')
        comment(board, task, body + '\n\n' + marker + '\nLa carte est terminée : réponse notée, aucune réexécution.')
        journal({'ts': time.strftime('%Y-%m-%dT%H:%M:%S'), 'type': 'report-decision', 'card': task, 'board': board,
                 'key': key, 'question': item['question'], 'answer': choice, 'label': label, 'source': 'mission-control'})
    ts = time.strftime('%Y-%m-%dT%H:%M:%S')

    def put(d):
        d['task'], d['board'] = task, board
        d['answers'][key] = {'choice': choice, 'text': text, 'ts': ts, 'question': item['question'],
                              'source': 'a-toi' if routed else 'fiche'}
    store.update(task, put)
    ack = 'Transmis : ' + label + (' (via À toi)' if routed else ' — noté sur la carte, sans la relancer')
    return {'ok': True, 'duplicate': False, 'label': label, 'ack': ack, 'routed': bool(routed), 'ts': ts}


def note(task, board, text, store, comment, journal, title=''):
    """Réponse libre sur le compte rendu (hors décision) : commentaire + mémorisation."""
    if not TASK_RE.fullmatch(str(task)):
        raise DecisionError('Carte invalide')
    text = ' '.join(str(text or '').split())
    if not text:
        raise DecisionError('Écris ta réponse.')
    if len(text) > MAX_TEXT:
        raise DecisionError('Réponse trop longue (%d caractères max).' % MAX_TEXT)
    ts = time.strftime('%Y-%m-%dT%H:%M:%S')
    for n in store.load(task)['notes']:
        if n['text'] == text:
            return {'ok': True, 'duplicate': True, 'ack': 'Déjà enregistré.'}
    comment(board, task, 'Réponse libre de Thibaud (compte rendu, Mission Control) : ' + text +
            '\n\nLa carte est terminée : réponse notée, aucune réexécution.')
    journal({'ts': ts, 'type': 'report-note', 'card': task, 'board': board, 'text': text, 'source': 'mission-control'})
    store.update(task, lambda d: (d['notes'].append({'ts': ts, 'text': text}), d.update(task=task, board=board)))
    return {'ok': True, 'duplicate': False, 'ack': 'Transmis : réponse notée sur la carte, sans la relancer.', 'ts': ts}


def seed(task, board, content, store, choice, source, ts, only=None):
    """Reprend des réponses DÉJÀ données ailleurs (commentaire de Thibaud) : aucune écriture externe, aucun commentaire."""
    items = parse(content)
    if not items:
        raise DecisionError('Aucune décision détectée')

    def put(d):
        d['task'], d['board'] = task, board
        for it in items:
            if only and it['n'] not in only or it['key'] in d['answers']:
                continue
            d['answers'][it['key']] = {'choice': choice, 'text': '', 'ts': ts, 'question': it['question'], 'source': source}
    store.update(task, put)
    return len(items)
