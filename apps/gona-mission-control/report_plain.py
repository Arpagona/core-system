"""Présentation en clair d'un compte rendu : une ou deux phrases de résultat, sans jargon.

Règle de Thibaud (24/12/2026) : « je ne veux plus de technique. je veux du français, et des vidéos ou images ».
Le compte rendu affiché montre d'abord le livrable visuel (voir `report_images`), puis le résultat concret en une ou
deux phrases de français courant, puis la question s'il y en a une. Les preuves, chiffres, chemins et diagnostics
restent dans la carte (champ `result`, côté serveur) : rien n'est supprimé, rien n'est affiché.

Sources du texte en clair, dans l'ordre :
1. section explicite `## En clair` du compte rendu (nouveau format de génération) ;
2. fiche de présentation `refonte/reports/en-clair.json` (comptes rendus déjà écrits, corrigés sans toucher la carte) ;
3. extraction prudente depuis « À retenir » / la conclusion (anciens comptes rendus), jargon retiré.
"""
import json
import re
from pathlib import Path

MAX_RESULT = 300
_CACHE = {}

_EN_CLAIR = re.compile(r'^(?:#{1,6}\s*)?(?:\*\*|__)?\s*en\s+clair\s*(?:\*\*|__)?\s*[:：.\-—–]?\s*$', re.I)
_HEADING = re.compile(r'^\s{0,3}(?:#{1,6}\s+\S|\*\*[^*]{2,80}\*\*\s*$|__[^_]{2,80}__\s*$)')
_CODE = re.compile(r'`([^`]*)`')
_TECH_MARKERS = re.compile(
    r'(sha(?:256)?\s*[:=]?\s*[0-9a-f]{4,}|t_[0-9a-f]{8,}|PR\s*#?\d+|#\d{1,5}\b|https?://\S+'
    r'|(?<![\w])(?:~|/(?:[A-Za-z0-9_.-]+/))[^\s,;)]+|MEDIA:\S+)', re.I)
_PAREN = re.compile(r'\(([^()]*)\)')
_TECH_IN_PAREN = re.compile(
    r'(sha|MHz|\bHz\b|°C|\bpx\b|→|=|t_[0-9a-f]|\d+\s*[×x]\s*\d+|(?:~|/home/)|/(?:[A-Za-z0-9_.-]+/)+|'
    r'/\s*10\b|\bv\d+\b|\b\d+[,.]?\d*\s*(?:s|min|Mo|Go|o|%)\b)', re.I)
_JURY = re.compile(
    r'(\bjury\b|\bverdict\b|\bDA\s*\d|r[ée]tention\s*\d|grand public\s*\d|\b\d+[,.]\d+\s*/\s*10\b|'
    r'\bnote\s*(?:≥|>=|:)?\s*\d)', re.I)
_SENT = re.compile(r'(?<=[.!?…])\s+')
_AWAIT = re.compile(r'(?<=[.!?…])\s*$')


def plain(text):
    """Texte lisible : retire le balisage Markdown, garde le contenu et la ponctuation."""
    s = str(text or '').replace('\r\n', '\n').replace('\r', '\n')
    s = re.sub(r'!\[([^\]]*)\]\([^)]+\)', r'\1', s)
    s = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', s)
    s = re.sub(r'^\s{0,3}#{1,6}\s*', '', s, flags=re.M)
    s = re.sub(r'^\s*>\s?', '', s, flags=re.M)
    s = re.sub(r'(\*\*|__|`)', '', s)
    return re.sub(r'\s+', ' ', s).strip()


def _code_spans(text):
    """Remplace les passages en code : on garde le mot simple, on retire chemins, identifiants et codes."""
    def repl(m):
        inner = m.group(1).strip()
        if not inner or _TECH_MARKERS.search(inner) or re.search(r'[/\\=_]|\d', inner):
            return ''
        return inner
    return _CODE.sub(repl, text)


def dejargon(text):
    """Retire le jargon d'une phrase technique : chemins, identifiants, mesures, notes de jury, parenthèses chiffrées."""
    s = _code_spans(str(text or ''))
    s = _TECH_MARKERS.sub('', s)
    s = _PAREN.sub(lambda m: '' if _TECH_IN_PAREN.search(m.group(1)) else m.group(0), s)
    s = plain(s)
    s = re.sub(r'\s+([,.])', r'\1', s)           # typographie française : l'espace avant : ; ! ? reste
    s = re.sub(r'\(\s*[,;:\-–—]*\s*\)', '', s)
    s = re.sub(r'\bdans\s+(?=(?:sur|au|aux?|le|la|les)\b)', '', s)
    s = re.sub(r'\s{2,}', ' ', s)
    out = []
    for sent in _SENT.split(s):
        sent = sent.strip(' ,;:–—-')
        if len(sent) < 12 or _JURY.search(sent):
            continue
        out.append(sent)
        if len(out) == 2:
            break
    return _cap(' '.join(out))


def _cap(text, limit=MAX_RESULT):
    s = re.sub(r'\s+', ' ', str(text or '')).strip()
    if len(s) <= limit:
        return s
    cut = s.rfind(' ', 0, limit)
    s = s[:cut if cut > limit * 0.6 else limit].rstrip(' ,;:–—-')
    if not _AWAIT.search(s):
        dot = max(s.rfind('. '), s.rfind('! '), s.rfind('? '), s.rfind('… '))
        if dot > limit * 0.4:
            return s[:dot + 1]
    return s if _AWAIT.search(s) else s + ' …'


def _clean_plain(text):
    """Texte déjà écrit en français courant (section En clair ou fiche de présentation) : simple nettoyage."""
    s = plain(_code_spans(str(text or '')))
    s = _TECH_MARKERS.sub('', s)
    s = re.sub(r'\(\s*[,;:\-–—]*\s*\)', '', s)
    s = re.sub(r'\s+([,.])', r'\1', s)           # typographie française : l'espace avant : ; ! ? reste
    return _cap(re.sub(r'\s{2,}', ' ', s).strip())


def _section(content, pattern):
    """Texte de la première section dont le titre correspond à `pattern` (jusqu'au titre suivant)."""
    lines = str(content or '').replace('\r\n', '\n').split('\n')
    start = -1
    for i, line in enumerate(lines):
        s = re.sub(r'^[\s#>*_❓🎯✅📌💡]+', '', line).strip().strip('*_').strip()
        if pattern.match(s):
            start = i
            break
    if start < 0:
        return ''
    out = []
    for line in lines[start + 1:]:
        if not line.strip():
            if out:
                break
            continue
        if _HEADING.match(line) and not line.lstrip().startswith(('-', '*')):
            break
        out.append(line.strip())
    return ' '.join(out).strip()


def en_clair(content):
    """Section explicite `## En clair` : texte déjà en français courant (nouveau format)."""
    return _clean_plain(_section(content, _EN_CLAIR))


def _points(a_retenir):
    pts = (a_retenir or {}).get('points') if isinstance(a_retenir, dict) else None
    return [p for p in (pts or []) if isinstance(p, dict) and p.get('text')]


def derive(a_retenir=None, conclusion='', content=''):
    """Ancien compte rendu sans texte en clair : extraction prudente, jargon retiré, jamais de phrase inventée."""
    for p in _points(a_retenir):
        if (p.get('label') or '').strip().lower() in ('résultat', 'resultat'):
            got = dejargon(p.get('text'))
            if got:
                return got
    got = dejargon(conclusion)
    if got:
        return got
    for p in _points(a_retenir):
        got = dejargon(p.get('text'))
        if got:
            return got
    return ''


def load_overrides(path):
    """Fiches de présentation des comptes rendus existants : {carte: {'result': ..., 'question': {...}}}."""
    if not path:
        return {}
    p = Path(path)
    try:
        st = p.stat()
    except OSError:
        return {}
    key = (str(p), st.st_mtime_ns, st.st_size)
    if key not in _CACHE:
        try:
            data = json.loads(p.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            data = {}
        _CACHE.clear()
        _CACHE[key] = data if isinstance(data, dict) else {}
    return _CACHE[key]


def build(content, conclusion='', a_retenir=None, overrides=None, task_id=''):
    """Vue en clair : {'result': '…', 'question': {...}|None, 'source': 'en_clair'|'fiche'|'derive'|'none'}."""
    content = str(content or '')
    ov = (overrides or {}).get(task_id) if isinstance(overrides, dict) and task_id else None
    ov = ov if isinstance(ov, dict) else {}
    result, source = en_clair(content), 'en_clair'
    if not result:
        result, source = _clean_plain(ov.get('result')), 'fiche'
    if not result:
        result, source = derive(a_retenir, conclusion, content), 'derive'
    if not result:
        source = 'none'
    question = ov.get('question') if isinstance(ov.get('question'), dict) else None
    return {'result': result, 'question': question, 'source': source}
