"""Images d'un compte rendu : celles que la carte Kanban porte réellement (artifacts de clôture, pièces jointes).

Règle de Thibaud (13/12/2026) : les images d'un compte rendu s'affichent DANS le compte rendu, sans cliquer ni ouvrir
la carte. Le texte `result` ne cite pas toujours le fichier : la source de vérité est la carte (événements `completed`
→ `artifacts`, table `task_attachments`, références `MEDIA:` déjà présentes dans le texte).

Sécurité :
- le navigateur ne reçoit jamais de chemin : une clé opaque `k` (12 hex du SHA-256 du chemin résolu) ;
- `/api/report-image` retrouve l'image dans LA carte demandée (jamais un chemin libre) puis revalide le fichier ;
- extension image, taille bornée, aucun nom secret, dossiers autorisés par `validate` (celui de `/api/media`).
"""
import hashlib
import json
import re
import sqlite3
import unicodedata
from pathlib import Path

IMAGE_EXT = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
             '.gif': 'image/gif', '.webp': 'image/webp', '.bmp': 'image/bmp'}
MAX_BYTES = 12_000_000
MAX_IMAGES = 12
DENIED_PARTS = {'.env', '.ssh', '.gnupg', '.netrc', 'token', 'credentials', 'id_rsa', 'id_ed25519', '.git-credentials'}
URL = '/api/report-image'
_MEDIA = re.compile(r'MEDIA:((?:/|~/)[^\s<>"\']+?\.(?:png|jpe?g|gif|webp|bmp))', re.I)


def key_of(path):
    return hashlib.sha256(str(path).encode('utf-8', 'replace')).hexdigest()[:12]


def _json(raw):
    try:
        obj = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return {}
    return obj if isinstance(obj, dict) else {}


def default_validate(raw, home=None):
    """Validation de repli (tests, usage hors serveur) : image existante sous le dossier personnel."""
    p = Path(str(raw).replace('~', str(home or Path.home()), 1) if str(raw).startswith('~') else str(raw))
    if not p.is_absolute() or '\x00' in str(p):
        raise ValueError('Chemin invalide')
    p = p.resolve(strict=True)
    h = Path(home or Path.home()).resolve()
    if h != p and h not in p.parents:
        raise ValueError('Image hors zone autorisée')
    if p.suffix.lower() not in IMAGE_EXT or not p.is_file():
        raise ValueError('Image uniquement')
    if p.stat().st_size > MAX_BYTES:
        raise ValueError('Image trop volumineuse')
    if any(part.lower() in DENIED_PARTS for part in p.parts):
        raise ValueError('Chemin refusé')
    return p, IMAGE_EXT[p.suffix.lower()]


def _candidates(conn, task_id, result):
    """Chemins bruts dans l'ordre : pièces jointes, puis artifacts des clôtures (anciennes → récentes), puis MEDIA: du texte."""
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
    return out


def card_images(conn, task_id, result='', validate=None, home=None):
    """Images valides de la carte : [{'k', 'name', 'path', 'ctype', 'size'}]."""
    check = validate or (lambda raw: default_validate(raw, home))
    seen, out = set(), []
    for raw in _candidates(conn, task_id, result):
        if Path(str(raw)).suffix.lower() not in IMAGE_EXT:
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
        seen.add(k)
        out.append({'k': k, 'name': path.name, 'path': path, 'ctype': ctype, 'size': size})
        if len(out) >= MAX_IMAGES:
            break
    return out


def _fold(text):
    """Texte sans accents ni casse + table (position repliée → position d'origine)."""
    out, idx = [], []
    for i, ch in enumerate(text):
        piece = {'œ': 'oe', 'Œ': 'oe', 'æ': 'ae', 'Æ': 'ae'}.get(ch) or ''.join(
            c for c in unicodedata.normalize('NFD', ch) if not unicodedata.combining(c))
        for c in piece.lower():
            out.append(c)
            idx.append(i)
    return ''.join(out), idx


def caption(name, text=''):
    """Légende : le nom du fichier, remplacé par la même expression telle qu'écrite dans le rapport (accents, majuscules)."""
    stem = Path(name).stem.replace('-', ' ').replace('_', ' ').strip()
    if not stem:
        return name
    if text and len(stem) > 3:
        folded, idx = _fold(text)
        m = re.search(r'(?<![a-z0-9])' + re.escape(stem.lower()) + r'(?![a-z0-9])', folded)
        if m:
            return text[idx[m.start()]:idx[m.end() - 1] + 1].strip()
    return stem[:1].upper() + stem[1:]


def public(images, task_id, result=''):
    """Forme envoyée au navigateur : jamais de chemin. Les images déjà citées par MEDIA: dans le texte sont omises (pas de doublon)."""
    cited = {Path(m).name for m in _MEDIA.findall(result or '')}
    out = []
    for im in images:
        if im['name'] in cited:
            continue
        out.append({'key': im['k'], 'name': im['name'], 'alt': caption(im['name'], result), 'bytes': im['size'],
                    'url': '%s?task=%s&k=%s' % (URL, task_id, im['k'])})
    return out


def find(conn, task_id, key, result='', validate=None, home=None):
    """Image de la carte portant cette clé, ou None. Aucun chemin n'est jamais accepté du client."""
    if not re.fullmatch(r'[0-9a-f]{12}', str(key or '')):
        return None
    for im in card_images(conn, task_id, result, validate, home):
        if im['k'] == key:
            return im
    return None
