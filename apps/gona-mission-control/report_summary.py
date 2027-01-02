"""« À retenir » : synthèse courte et fidèle d'un compte rendu.

Règle Thibaud du 23/12/2026 : tout compte rendu met en avant ce qu'il faut lire
(résultat, impact, éventuelle décision/recommandation) en quelques phrases courtes
et espacées. Les détails techniques restent dans le compte rendu complet, accessible
intégralement. Ce module ne fabrique rien : il lit une section `À retenir` explicite
quand elle existe (nouveau format de génération), sinon il extrait les phrases
utiles du compte rendu existant (conclusion en tête, section de recommandation).
"""
import re

MAX_POINTS = 4
POINT_CHARS = 300
LABELS = ('Résultat', 'Impact', 'Décision', 'Recommandation')

_EMOJI_HEAD = re.compile(r'^[^\w\s]{0,6}\s*')
_AR_HEAD = re.compile(r'^(?:#{1,6}\s*)?(?:\*\*|__)?\s*[àa]\s*retenir\s*(?:\*\*|__)?\s*[:：.\-—–]?\s*$', re.I)
_STOP_LINE = re.compile(
    r'^(?:#{1,6}\s+|\*\*[^*]{2,90}\*\*\s*$|__[^_]{2,90}__\s*$|'
    r'[A-ZÀ-Ý][A-ZÀ-Ý0-9 \'’\-—/&()]{3,}\s*$)')
_RECO_HEAD = re.compile(
    r'^(action[s]?\s+recommand[ée]e[s]?|recommandation[s]?|recommand[ée]e?s?|'
    r'prochaine[s]?\s+[ée]tape[s]?|prochaine\s+action|prochains?\s+pas|'
    r'[àa]\s+d[ée]cider|d[ée]cision[s]?\s+attendue[s]?|d[ée]cision[s]?|'
    r'question[s]?\s+[àa]\s+trancher)[^:]{0,50}$', re.I)
_LABEL_LINE = re.compile(
    r'^(?:\*\*|__)?\s*'
    r'(r[ée]sultat|impact|d[ée]cision|recommandation|action\s+recommand[ée]e|'
    r'[àa]\s+savoir|point\s+cl[ée]|[àa]\s+retenir)'
    r'\s*(?:\*\*|__)?\s*[:\-–—]\s*(.+)$', re.I)
_BULLET = re.compile(r'^\s*(?:[-*•–—]\s+|\d{1,2}[.)]\s+)')
_BAD = re.compile(r'(?:https?://\S+|`[^`]*`|\[[^\]]*\]\([^)]*\))')


def plain(text):
    """Texte lisible : retire le balisage Markdown, garde le contenu."""
    s = str(text or '').replace('\r\n', '\n').replace('\r', '\n')
    s = re.sub(r'!\[([^\]]*)\]\([^)]+\)', r'\1', s)
    s = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', s)
    s = re.sub(r'^\s*>\s?', '', s, flags=re.M)
    s = re.sub(r'[*_`#]+', '', s)
    return re.sub(r'\s+', ' ', s).strip()


def _clean_line(line):
    return str(line or '').strip().strip('*_').strip()


def _short(text, limit=POINT_CHARS):
    s = plain(text)
    if len(s) <= limit:
        return s
    ends = [m.end() for m in re.finditer(r'[.!?…][»”"]?(?=\s|$)', s) if m.end() <= limit]
    if ends:
        return s[:ends[-1]]
    cut = s.rfind(' ', 0, limit)
    return s[:cut].rstrip(' ,;:') + ' …' if cut > 0 else s.split(' ', 1)[0]


def _sentences(text):
    """Phrases complètes d'un paragraphe ; une fin tronquée n'est pas inventée."""
    out = []
    for part in re.split(r'(?<=[.!?…])\s+', plain(text)):
        part = part.strip()
        if len(part) >= 12:
            out.append(part)
    return out


def _label_and_text(line):
    raw = str(line or '').strip()
    raw = _BULLET.sub('', raw).strip()
    m = _LABEL_LINE.match(raw)
    if m:
        label = m.group(1).strip().lower()
        if label.startswith('action'):
            label = 'recommandation'
        if label.startswith('point') or 'savoir' in label or 'retenir' in label:
            label = ''
        else:
            label = label[0].upper() + label[1:]
        return label, plain(m.group(2))
    return '', plain(raw)


def _find_heading(lines, pattern):
    for i, line in enumerate(lines):
        s = _clean_line(line)
        s = _EMOJI_HEAD.sub('', s).strip()
        if pattern.match(s):
            return i
    return -1


def _block_after(lines, i):
    out = []
    for line in lines[i + 1:]:
        raw = line.strip()
        if not raw:
            if out:
                break
            continue
        if _STOP_LINE.match(line) or raw.startswith('#'):
            break
        out.append(line)
    return out


def _explicit(content):
    lines = str(content or '').replace('\r\n', '\n').split('\n')
    i = _find_heading(lines, _AR_HEAD)
    if i < 0:
        return None
    points = []
    for raw in _block_after(lines, i):
        stripped = raw.strip()
        if _BULLET.match(stripped) or _LABEL_LINE.match(stripped.strip('*_')):
            label, text = _label_and_text(stripped)
            if len(text) >= 8:
                points.append({'label': label, 'text': _short(text)})
        elif len(stripped) > 20:
            for sent in _sentences(stripped):
                label, text = _label_and_text(sent)
                if len(text) >= 12:
                    points.append({'label': label, 'text': _short(text)})
        if len(points) >= MAX_POINTS:
            break
    if not points:
        return None
    points = points[:MAX_POINTS]
    # Un « À retenir » explicite garde l'ordre de son auteur ; pas de label inventé.
    return points


def _recommendation(content):
    lines = str(content or '').replace('\r\n', '\n').split('\n')
    i = _find_heading(lines, _RECO_HEAD)
    if i >= 0:
        items = []
        for raw in _block_after(lines, i):
            if _BULLET.match(raw) or re.match(r'^\d{1,2}[.)]\s', raw.strip()):
                _, text = _label_and_text(raw)
                if len(text) >= 12:
                    items.append(text)
        if not items:
            items = _sentences(' '.join(_block_after(lines, i)))[:2]
        if items:
            clean = [re.sub(r'[.;]\s*$', '', x).strip() for x in items[:2] if x.strip()]
            text = ' ; '.join(_short(x, 165) for x in clean)
            if len(items) > 2 or len(' ; '.join(items)) > 300 or len(text) >= 160 and text.endswith('…'):
                text += ' …'
            heading = plain(lines[i])
            label = 'Décision' if re.search(
                r'(d[ée]cid|d[ée]cis|trancher|choix|faut-il|doit-on|veux-tu|souhaites-tu|\?)', heading, re.I) else 'Recommandation'
            return {'label': label, 'text': _short(text)}
    # Repli : phrase porteuse d'une action ou d'un point à trancher.
    for line in lines:
        for sent in _sentences(line):
            if len(sent) < 20:
                continue
            if re.search(r'(aucune\s+(?:d[ée]cision|action)|rien\s+[àa]\s+d[ée]cider)', sent, re.I):
                continue
            if re.search(r'([àa]\s+d[ée]cider|d[ée]cision\s+attendue|reste\s+[àa]\s+d[ée]cider|'
                         r'[àa]\s+traiter\s+par\s+d[ée]cision|action\s+recommand[ée]e|'
                         r'prochaine\s+[ée]tape|il\s+faut\s+d[ée]cider|\bje\s+recommande\b)', sent, re.I):
                label = 'Décision' if re.search(r'(d[ée]cid|d[ée]cis|trancher|choix)', sent, re.I) else 'Recommandation'
                return {'label': label, 'text': _short(sent)}
    return None


def _lead_from_content(content):
    """Premier paragraphe narratif du rapport, hors titre, tableau, liste ou légende."""
    text = str(content or '').replace('\r\n', '\n')
    blocks = re.split(r'\n\s*\n', text)
    for idx, block in enumerate(blocks):
        raw = block.strip()
        if not raw:
            continue
        first = raw.split('\n', 1)[0].strip()
        flat = plain(raw)
        if raw.startswith('#') or raw.startswith('|') or _BULLET.match(raw.split('\n', 1)[0].strip()):
            continue
        if _STOP_LINE.match(raw.split('\n', 1)[0].strip()) and '\n' not in raw:
            continue
        if idx == 0 and (re.search(r'(carte t_|^RAPPORT COMPLET|^Compte rendu)', flat, re.I)
                         or not re.search(r'[.!?…]', flat)):
            continue            # première ligne = titre, pas une synthèse
        if re.match(r'^(condition de fin|pr[eé]requis|contexte|brief)\b', first, re.I) and '\n' in raw:
            continue
        if len(flat) >= 40 and re.search(r'[.!?…]', flat):
            return raw
    return ''


def _complete_sentences(text):
    """Phrases du texte, sans la fin tronquée (une synthèse coupée ne devient pas un faux résumé)."""
    parts = _sentences(text)
    if not parts:
        return []
    if re.search(r'[.!?…]\s*$', plain(text)):
        return parts
    return [p for p in parts if re.search(r'[.!?…]$', p)]


def a_retenir(content='', conclusion='', text=''):
    """Retourne {'source': 'explicit'|'derive'|'none', 'points': [{'label','text'}]}."""
    content = str(content or '')
    concl = str(conclusion or '')
    joined = content if content.strip() else str(text or '')
    if not joined.strip() and not concl.strip():
        return {'source': 'none', 'points': []}
    pts = _explicit(joined)
    if pts:
        return {'source': 'explicit', 'points': pts}
    truncated = bool(concl.strip()) and not re.search(r'[.!?…]\s*$', plain(concl))
    lead = _complete_sentences(concl)
    if truncated and (len(lead) < 2 or len(lead[0]) > 260):
        # Résumé de clôture coupé (souvent à 400 caractères) : le premier paragraphe du rapport est plus sûr.
        better = _complete_sentences(_lead_from_content(joined))
        if better:
            lead = better
    if not lead:
        # Conclusion absente ou coupée avant toute phrase complète : premier paragraphe du rapport.
        lead = _complete_sentences(_lead_from_content(joined))
    points = []
    if lead:
        points.append({'label': 'Résultat', 'text': _short(lead[0])})
        if len(lead) > 1:
            points.append({'label': 'Impact', 'text': _short(lead[1], 260)})
        if len(lead) > 2 and len(lead[2]) >= 30:
            points.append({'label': '', 'text': _short(lead[2], 240)})
    reco = _recommendation(joined)
    if reco:
        points.append(reco)
    if not points:
        # Dernier repli honnête : un extrait court du texte, jamais un titre inventé.
        first = _sentences(joined)
        if first:
            points.append({'label': 'Résultat', 'text': _short(first[0])})
    if not points:
        return {'source': 'none', 'points': []}
    return {'source': 'derive', 'points': points[:MAX_POINTS]}


def context_from_report(key, title, date, report, text=''):
    """Bloc de contexte transmis à GONA quand Thibaud répond à ce compte rendu."""
    rep = report or {}
    content = str(rep.get('content') or '')
    concl = str(rep.get('conclusion') or '')
    ar = rep.get('a_retenir') or a_retenir(content or text, concl)
    head = str(title or 'Compte rendu').strip()
    lines = ['[Réponse de Thibaud au compte rendu « %s » du %s — réf %s]' % (head, date, key)]
    pts = (ar or {}).get('points') or []
    if pts:
        lines.append('À retenir :')
        for p in pts:
            lab = (p.get('label') or '').strip()
            lines.append(('- %s : %s' % (lab, p.get('text') or '')) if lab else ('- %s' % (p.get('text') or '')))
    excerpt = ''
    if content:
        excerpt = content.strip()
    elif concl:
        excerpt = concl.strip()
    else:
        excerpt = str(text or '').strip()
    if excerpt:
        if len(excerpt) > 1200:
            excerpt = excerpt[:1200].rstrip() + ' …'
        lines.append('Extrait du compte rendu :')
        lines.append(excerpt)
    return '\n'.join(lines)
