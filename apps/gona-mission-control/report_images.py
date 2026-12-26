"""Médias d'un compte rendu : vidéos et images que la carte porte réellement.

Règle de Thibaud (13/12/2026, précisée le 24/12/2026) : le livrable visuel d'un compte rendu s'affiche EN TÊTE,
DANS le compte rendu, sans cliquer ni ouvrir la carte — vidéo avec lecteur intégré, image agrandissable. Le texte
`result` ne cite pas toujours le fichier : la source de vérité est la carte (événements `completed` → `artifacts`,
table `task_attachments`, références `MEDIA:` et chemins cités dans le texte du rapport).

Sécurité :
- le navigateur ne reçoit jamais de chemin : une clé opaque `k` (12 hex du SHA-256 du chemin résolu) ;
- `/api/report-image` et `/api/report-media` retrouvent le média dans LA carte demandée (jamais un chemin libre)
  puis revalident le fichier ;
- extension autorisée (image ou MP4/WebM), taille bornée, aucun nom secret, dossiers autorisés par `validate`.
"""
import hashlib
import json
import re
import sqlite3
import unicodedata
from pathlib import Path

IMAGE_EXT = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
             '.gif': 'image/gif', '.webp': 'image/webp', '.bmp': 'image/bmp'}
VIDEO_EXT = {'.mp4': 'video/mp4', '.webm': 'video/webm'}
MEDIA_EXT = dict(IMAGE_EXT)
MEDIA_EXT.update(VIDEO_EXT)
MAX_BYTES = 12_000_000
MAX_VIDEO_BYTES = 400_000_000
MAX_IMAGES = 12
MAX_VIDEOS = 4
DENIED_PARTS = {'.env', '.ssh', '.gnupg', '.netrc', 'token', 'credentials', 'id_rsa', 'id_ed25519', '.git-credentials'}
URL = '/api/report-image'          # images (route historique, conservée)
URL_MEDIA = '/api/report-media'    # vidéos et images (lecteur intégré, Range)
_MEDIA = re.compile(r'MEDIA:((?:/|~/)[^\s<>"\']+?\.(?:png|jpe?g|gif|webp|bmp|mp4|webm))', re.I)
_CITED = re.compile(r'(?<![\w:])((?:~|/)[^\n`"\'<>|;,)\]]*?\.(?:png|jpe?g|gif|webp|bmp|mp4|webm))(?![A-Za-z0-9])', re.I)
POSTER_NAMES = ('apercu.jpg', 'apercu.jpeg', 'apercu.png', 'poster.jpg', 'poster.png', 'affiche.jpg', 'affiche.png')


def kind_of(path):
    ext = Path(str(path)).suffix.lower()
    if ext in VIDEO_EXT:
        return 'video'
    if ext in IMAGE_EXT:
        return 'image'
    return ''


def key_of(path):
    return hashlib.sha256(str(path).encode('utf-8', 'replace')).hexdigest()[:12]


def _json(raw):
    try:
        obj = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return {}
    return obj if isinstance(obj, dict) else {}


def default_validate(raw, home=None):
    """Validation de repli (tests, usage hors serveur) : image ou vidéo existante sous le dossier personnel."""
    p = Path(str(raw).replace('~', str(home or Path.home()), 1) if str(raw).startswith('~') else str(raw))
    if not p.is_absolute() or '\x00' in str(p):
        raise ValueError('Chemin invalide')
    p = p.resolve(strict=True)
    h = Path(home or Path.home()).resolve()
    if h != p and h not in p.parents:
        raise ValueError('Média hors zone autorisée')
    if p.suffix.lower() not in MEDIA_EXT or not p.is_file():
        raise ValueError('Image ou vidéo uniquement')
    limit = MAX_VIDEO_BYTES if kind_of(p) == 'video' else MAX_BYTES
    if p.stat().st_size > limit:
        raise ValueError('Média trop volumineux')
    if any(part.lower() in DENIED_PARTS for part in p.parts):
        raise ValueError('Chemin refusé')
    return p, MEDIA_EXT[p.suffix.lower()]


def _candidates(conn, task_id, result):
    """Chemins bruts dans l'ordre : pièces jointes, puis artifacts des clôtures (anciennes → récentes),
    puis MEDIA: et chemins cités dans le texte du rapport."""
    out = []
    try:
        for (p,) in conn.execute('select stored_path from task_attachments where task_id=? order by created_at, id', (task_id,)):
            out.append(str(p))
    except sqlite3.Error:
        pass   # base sans pièces jointes (anciennes versions, tests)
    for (payload,) in conn.execute("select payload from task_events where task_id=? and kind='completed' order by id", (task_id,)):
        arts = _json(payload).get('artifacts')
        if isinstance(arts, list):
            out.extend(a for a in arts if isinstance(a, str))
    out.extend(_MEDIA.findall(result or ''))
    out.extend(_CITED.findall(result or ''))
    return out


def _poster_of(video, validate):
    """Affiche du lecteur : image voisine de la vidéo (Apercu.jpg, poster.jpg, <même nom>.jpg…), sinon None."""
    folder, stem = video.parent, video.stem.lower()
    wanted = [stem + '.jpg', stem + '.jpeg', stem + '.png'] + list(POSTER_NAMES)
    try:
        here = {f.name.lower(): f for f in folder.iterdir() if f.is_file()}
    except OSError:
        return None
    for name in wanted:
        cand = here.get(name)
        if cand is None or cand == video:
            continue
        try:
            path, ctype = validate(str(cand))
        except (ValueError, OSError, RuntimeError):
            continue
        path = Path(path)
        if kind_of(path) != 'image':
            continue
        return {'k': key_of(path), 'path': path, 'ctype': ctype, 'size': path.stat().st_size}
    return None


def card_media(conn, task_id, result='', validate=None, home=None):
    """Médias valides de la carte, vidéos d'abord : [{'k','kind','name','path','ctype','size','poster'}]."""
    check = validate or (lambda raw: default_validate(raw, home))
    seen, out, posters, videos, images = set(), [], set(), 0, 0
    by_content = {}                 # même fichier joint deux fois (pièce jointe + chemin cité) : un seul média
    for raw in _candidates(conn, task_id, result):
        kind = kind_of(raw)
        if not kind:
            continue
        try:
            path, ctype = check(raw)
            path = Path(path)
            size = path.stat().st_size
        except (ValueError, OSError, RuntimeError):
            continue
        k = key_of(path)
        if k in seen:
            continue
        twin = by_content.get((path.name.lower(), kind, size))
        poster = _poster_of(path, check) if kind == 'video' else None
        if twin is not None:        # copie du même fichier ailleurs : on garde la première, on complète l'affiche
            if poster and not twin.get('poster'):
                twin['poster'] = poster
                posters.add(poster['k'])
            seen.add(k)
            continue
        if kind == 'video' and videos >= MAX_VIDEOS:
            continue
        if kind == 'image' and images >= MAX_IMAGES:
            continue
        if poster:
            posters.add(poster['k'])
        seen.add(k)
        item = {'k': k, 'kind': kind, 'name': path.name, 'path': path, 'ctype': ctype, 'size': size, 'poster': poster}
        by_content[(path.name.lower(), kind, size)] = item
        out.append(item)
        if kind == 'video':
            videos += 1
        else:
            images += 1
    # l'affiche d'une vidéo n'est pas recomptée comme une image séparée ; la vidéo passe devant
    out = [x for x in out if not (x['kind'] == 'image' and x['k'] in posters)]
    out.sort(key=lambda x: 0 if x['kind'] == 'video' else 1)
    return out


def card_images(conn, task_id, result='', validate=None, home=None):
    """Images seules de la carte : [{'k', 'name', 'path', 'ctype', 'size'}] (route et contrat historiques)."""
    return [{'k': m['k'], 'name': m['name'], 'path': m['path'], 'ctype': m['ctype'], 'size': m['size']}
            for m in card_media(conn, task_id, result, validate, home) if m['kind'] == 'image']


def _fold(text):
    """Texte sans accents ni casse + table (position repliée → position d'origine)."""
    out, idx = [], []
    for i, ch in enumerate(text):
        piece = {'œ': 'oe', 'Œ': 'oe', 'æ': 'ae', 'Æ': 'ae', '-': ' ', '_': ' ', '–': ' ', '—': ' '}.get(ch) or ''.join(
            c for c in unicodedata.normalize('NFD', ch) if not unicodedata.combining(c))
        for c in piece.lower():
            out.append(c)
            idx.append(i)
    return ''.join(out), idx


def caption(name, text='', fallback=True):
    """Légende visible : la même expression, telle qu'écrite dans le rapport (accents, majuscules), si elle y figure ;
    sinon (`fallback=True`) les mots du fichier sans extension ni tiret (« Planche_Finale.png » → « Planche Finale »).
    La légende AFFICHÉE sous le média n'utilise que l'expression du rapport (`fallback=False`) : un nom de fichier
    n'apparaît jamais à l'écran."""
    stem = Path(name).stem.replace('-', ' ').replace('_', ' ').strip()
    if not stem:
        return ''
    if text and len(stem) > 3:
        folded, idx = _fold(text)
        m = re.search(r'(?<![a-z0-9])' + re.escape(stem.lower()) + r'(?![a-z0-9])', folded)
        if m:
            return text[idx[m.start()]:idx[m.end() - 1] + 1].strip()
    return (stem[:1].upper() + stem[1:]) if fallback else ''


def public(images, task_id, result=''):
    """Images seules (contrat historique) : jamais de chemin. Les images déjà citées par MEDIA: sont omises."""
    cited = {Path(m).name for m in _MEDIA.findall(result or '')}
    out = []
    for im in images:
        if im['name'] in cited:
            continue
        cap = caption(im['name'], result)
        out.append({'key': im['k'], 'name': im['name'], 'alt': cap or im['name'],
                    'caption': caption(im['name'], result, fallback=False), 'bytes': im['size'],
                    'url': '%s?task=%s&k=%s' % (URL, task_id, im['k'])})
    return out


def public_media(media, task_id, result=''):
    """Médias du compte rendu, dans l'ordre d'affichage (vidéo puis images) : jamais de chemin."""
    out = []
    for m in media:
        cap = caption(m['name'], result)
        item = {'key': m['k'], 'kind': m['kind'], 'name': m['name'],
                'alt': cap or ('Vidéo du compte rendu' if m['kind'] == 'video' else 'Image du compte rendu'),
                'caption': caption(m['name'], result, fallback=False), 'bytes': m['size'],
                'url': '%s?task=%s&k=%s' % (URL_MEDIA if m['kind'] == 'video' else URL, task_id, m['k'])}
        poster = m.get('poster')
        if poster:
            item['poster'] = {'key': poster['k'], 'url': '%s?task=%s&k=%s' % (URL, task_id, poster['k'])}
        out.append(item)
    return out


def find(conn, task_id, key, result='', validate=None, home=None):
    """Média de la carte portant cette clé (image, vidéo ou affiche), ou None. Aucun chemin n'est accepté du client."""
    if not re.fullmatch(r'[0-9a-f]{12}', str(key or '')):
        return None
    for m in card_media(conn, task_id, result, validate, home):
        if m['k'] == key:
            return m
        poster = m.get('poster')
        if poster and poster['k'] == key:
            return {'k': poster['k'], 'kind': 'image', 'name': poster['path'].name, 'path': poster['path'],
                    'ctype': poster['ctype'], 'size': poster['size'], 'poster': None}
    return None
