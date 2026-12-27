"""Leçons privées du profil. Pas de cache ni de modification du contenu."""
import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo


def present(root):
    try:
        return (root / 'lecons.json').is_file()
    except OSError:
        return False


def texte(obj, key):
    value = obj[key]
    if not isinstance(value, str) or not value.strip():
        raise ValueError(key)
    return value.strip()


def lire(root, today=None):
    try:
        data = json.loads((root / 'lecons.json').read_text(encoding='utf8'))
        debut = datetime.strptime(data['debut'], '%Y-%m-%d').date()
        droits = {k: texte(data['droits'], k) for k in ('gona', 'toi')}
        lessons = []
        seen = set()
        for item in data['lecons']:
            row = {k: texte(item, k) for k in ('id', 'titre', 'geste', 'raison', 'exemple')}
            key = row['id']
            if not re.fullmatch(r'[a-z0-9_-]{1,60}', key) or key in seen:
                raise ValueError('id')
            seen.add(key)
            row['lue'] = (root / 'lectures' / key).is_file()
            lessons.append(row)
        if not lessons:
            raise ValueError('vide')
        today = today or datetime.now(ZoneInfo('Europe/Paris')).date()
        jour = max(0, (today - debut).days)
        cycle = 2 * len(lessons)
        index = jour // 2 if jour < cycle else ((jour - cycle) // 7) % len(lessons)
        return dict(lecons=lessons, droits=droits, index=index, jour=jour)
    except FileNotFoundError:
        return {'absent': True}
    except (OSError, KeyError, TypeError, ValueError, RecursionError):
        return {'invalide': True}


def marquer(root, key, lue):
    if type(lue) is not bool or not any(x['id'] == key for x in lire(root).get('lecons', [])):
        raise ValueError('Leçon ou état inconnu')
    path = root / 'lectures' / key
    if lue:
        path.parent.mkdir(exist_ok=True)
        path.touch()
    else:
        path.unlink(missing_ok=True)
    return {'lue': path.is_file()}


def rappel(data):
    if not data.get('lecons'):
        return ''
    cycle = 2 * len(data['lecons'])
    if data['jour'] < cycle or (data['jour'] - cycle) % 7:
        return ''
    item = data['lecons'][data['index']]
    return 'Bonnes pratiques · ' + ' '.join(item['titre'].split())[:100]
