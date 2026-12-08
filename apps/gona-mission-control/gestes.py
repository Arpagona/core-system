"""Gestes de Thibaud : « À toi ». Un geste = une carte Pilotage en attente de Thibaud, avec un contexte et une durée.

Support (décision 08/12/2026) : une convention dans le corps de la carte, lue comme les autres champs de carte
(`pdca.ligne_carte`). Aucune base, aucune étiquette, aucun champ à ajouter à Kanban.

    Contexte : @maison            (@maison, @ordi, @téléphone, @atelier)
    Durée : 2 min                 (« 2 min », « 1 h », « 1h30 »)
    Geste : lancer `hermes mcp login finom` sur le Ryzen     (facultatif ; sinon le titre de la carte)

Cartes que le contexte d'exécution ne peut pas modifier (ou à ne pas modifier) : même trois champs dans `pdca.json`, clé
`gestes` (`{"t_xxxxxxxx": {"contexte": "@maison", "duree": "2 min", "geste": "…"}}`). Le corps de la carte l'emporte
champ par champ ; la surcharge seule ne crée jamais un geste : la carte doit rester en attente de Thibaud.

Est un geste : carte non terminée, en attente de Thibaud (`blocked` ou `block_kind = needs_input`), avec une ligne
« Contexte : ». Une carte projet en attente sans ligne « Contexte : » reste un projet : elle vit dans le PDCA.
Lecture seule : rien n'est écrit dans les cartes. Cloisonnement : chaque geste porte le tenant de sa carte ;
l'interface filtre par domaine comme le PDCA. Bibliothèque standard seulement.

Usage : `python3 gestes.py brief` (3 gestes du jour pour le brief 07:30) · `python3 gestes.py liste` (JSON).
"""
import json
import os
import re
import sqlite3
import sys
import unicodedata
from contextlib import closing
from pathlib import Path

from pdca import ligne_carte, TERMINEES

CONTEXTES = ('@maison', '@ordi', '@téléphone', '@atelier')
A_CLASSER = '@à-classer'     # contexte écrit mais inconnu (faute de frappe) : visible, jamais perdu
LIBELLES = {'@maison': 'Chez moi', '@ordi': 'Sur l\'ordinateur', '@téléphone': 'Au téléphone', '@atelier': 'À l\'atelier',
            A_CLASSER: 'Contexte à corriger'}
ALIAS = {'@maison': '@maison', '@home': '@maison', '@chez-moi': '@maison',
         '@ordi': '@ordi', '@ordinateur': '@ordi', '@pc': '@ordi', '@ryzen': '@ordi',
         '@telephone': '@téléphone', '@téléphone': '@téléphone', '@tel': '@téléphone', '@tél': '@téléphone', '@phone': '@téléphone',
         '@atelier': '@atelier', '@lab': '@atelier'}
MAX_BRIEF = 3


def _sans_accent(t):
    return ''.join(c for c in unicodedata.normalize('NFD', t) if unicodedata.category(c) != 'Mn')


def contexte(valeur):
    """« @Maison », « @telephone »… → contexte canonique ; None si la ligne est absente ; A_CLASSER si inconnu."""
    brut = (valeur or '').strip().split()[0].lower() if (valeur or '').strip() else ''
    if not brut:
        return None
    if not brut.startswith('@'):
        brut = '@' + brut
    return ALIAS.get(brut) or ALIAS.get(_sans_accent(brut)) or A_CLASSER


def minutes(texte):
    """« 2 min », « 1 h », « 1h30 », « 45min » → minutes (int) ; None si absent ou illisible."""
    t = (texte or '').lower().replace(',', '.')
    m = re.search(r'(\d+(?:\.\d+)?)\s*h(?:eures?)?\s*(\d+)?', t)
    if m:
        return round(float(m.group(1)) * 60 + (int(m.group(2)) if m.group(2) else 0))
    m = re.search(r'(\d+(?:\.\d+)?)\s*(?:min|mn|minutes?|m\b)', t)
    if m:
        return max(1, round(float(m.group(1))))
    m = re.search(r'(\d+)\s*(?:s|sec|secondes?)\b', t)
    return 1 if m else None


def duree_texte(mn):
    if mn is None:
        return 'durée à estimer'
    if mn < 60:
        return '%d min' % mn
    h, r = divmod(mn, 60)
    return '%d h' % h if not r else '%d h %02d' % (h, r)


def attend_thibaud(c):
    return c.get('status') not in TERMINEES and (c.get('status') == 'blocked' or c.get('block_kind') == 'needs_input')


def geste_de(c, surcharges=None):
    """Dictionnaire d'un geste si la carte en est un, sinon None. `surcharges` : dict id → champs (pdca.json, clé `gestes`)."""
    if not c or not attend_thibaud(c):
        return None
    sur = (surcharges or {}).get(c['id']) or {}
    sur = sur if isinstance(sur, dict) else {}
    body = c.get('body')
    ctx = contexte(ligne_carte(body, 'Contexte') or sur.get('contexte'))
    if ctx is None:
        return None
    mn = minutes(ligne_carte(body, 'Durée') or ligne_carte(body, 'Duree') or sur.get('duree'))
    titre = c.get('title') or c['id']
    return {'id': c['id'], 'titre': titre, 'geste': (ligne_carte(body, 'Geste') or sur.get('geste') or titre).replace('`', ''),
            'contexte': ctx, 'duree_min': mn, 'duree': duree_texte(mn), 'statut': c.get('status') or '',
            'priorite': c.get('priority') or 0, 'tenant': c.get('tenant') or ''}


def _cle(g):
    return (-g['priorite'], g['duree_min'] if g['duree_min'] is not None else 10 ** 6, g['id'])


def decisions(cartes, surcharges=None):
    """« Ce qui attend ta décision » : cartes en attente de Thibaud ou à valider (`review`), qui ne sont pas des gestes.
    `quoi` = prochaine action ou décision attendue écrite dans la carte (vide si absente : jamais inventée)."""
    sortie = []
    for c in cartes:
        if c.get('status') in TERMINEES or geste_de(c, surcharges):
            continue
        if not (c.get('block_kind') == 'needs_input' or c.get('status') in ('blocked', 'review')):
            continue
        quoi = ligne_carte(c.get('body'), 'Prochaine action') or ligne_carte(c.get('body'), 'Décision attendue')
        if quoi.lower().startswith('aucune'):
            quoi = ''
        sortie.append({'id': c['id'], 'titre': c.get('title') or c['id'], 'quoi': quoi, 'statut': c.get('status') or '',
                       'priorite': c.get('priority') or 0, 'tenant': c.get('tenant') or ''})
    sortie.sort(key=lambda d: (-d['priorite'], d['id']))
    return sortie


def _tous(cartes, surcharges):
    return sorted((g for g in (geste_de(c, surcharges) for c in cartes) if g), key=_cle)


def snapshot(cartes, surcharges=None):
    """cartes : liste de dicts Kanban (board Pilotage). Renvoie les gestes à plat et groupés par contexte."""
    gestes = _tous(cartes, surcharges)
    groupes = []
    for ctx in CONTEXTES + (A_CLASSER,):
        liste = [g for g in gestes if g['contexte'] == ctx]
        if liste or ctx in CONTEXTES:
            groupes.append({'contexte': ctx, 'libelle': LIBELLES[ctx], 'gestes': liste,
                            'minutes': sum(g['duree_min'] or 0 for g in liste)})
    return {'total': len(gestes), 'groupes': groupes, 'contextes': list(CONTEXTES), 'decisions': decisions(cartes, surcharges)}


def du_jour(cartes, maximum=MAX_BRIEF, surcharges=None):
    """Les gestes du brief : au plus `maximum`, les plus prioritaires puis les plus courts, rendus triés par contexte."""
    gestes = _tous(cartes, surcharges)
    choisis = gestes[:maximum]
    ordre = {c: i for i, c in enumerate(CONTEXTES + (A_CLASSER,))}
    choisis.sort(key=lambda g: (ordre[g['contexte']],) + _cle(g))
    return choisis, len(gestes) - len(choisis)


def texte_brief(cartes, maximum=MAX_BRIEF, surcharges=None):
    choisis, reste = du_jour(cartes, maximum, surcharges)
    L = ['=== GESTES DU JOUR (À toi : cartes Pilotage en attente de Thibaud ; gestes.py) ===']
    if not choisis:
        L.append('Aucun geste en attente. Ne rien inventer.')
        return L
    L.append('>>> À REPRODUIRE tels quels dans le brief (3 au plus, triés par contexte), sans reformuler :')
    for g in choisis:
        L.append('- %s · %s · %s (carte %s)' % (g['contexte'], g['duree'], g['geste'], g['id']))
    if reste:
        L.append('(+ %d autre%s dans Mission Control, vue « À toi »)' % (reste, 's' if reste > 1 else ''))
    return L


def texte_contexte(cartes, ctx='@maison', surcharges=None):
    """Texte de notification : « N gestes @maison : … ». Vide s'il n'y en a aucun."""
    liste = [g for g in _tous(cartes, surcharges) if g['contexte'] == ctx]
    if not liste:
        return ''
    return '%d geste%s %s : %s' % (len(liste), 's' if len(liste) > 1 else '', ctx,
                                   ' ; '.join('%s (%s)' % (g['geste'], g['duree']) for g in liste))


def cartes_depuis_db(chemin=None):
    """Lecture seule du board Pilotage (défaut ~/.hermes/kanban.db, ou GONA_MC_KANBAN_DB)."""
    chemin = Path(chemin or os.environ.get('GONA_MC_KANBAN_DB') or Path.home() / '.hermes/kanban.db')
    with closing(sqlite3.connect(chemin.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)) as c:
        c.row_factory = sqlite3.Row
        return [dict(r) for r in c.execute('select id,title,status,priority,tenant,body,block_kind from tasks')]


def surcharges_depuis_fichier(chemin=None):
    """Clé `gestes` de pdca.json (vide si absente ou illisible : le corps des cartes suffit)."""
    import pdca
    try:
        d = json.loads(Path(chemin or pdca.default_path()).read_text(encoding='utf-8')).get('gestes')
    except (OSError, ValueError, AttributeError):
        return {}
    return d if isinstance(d, dict) else {}


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    try:
        cartes = cartes_depuis_db(sys.argv[2] if len(sys.argv) > 2 else None)
    except Exception as e:   # le brief signale l'indisponibilité, il n'invente rien
        sys.exit('GESTES INDISPONIBLES : %s' % e)
    sur = surcharges_depuis_fichier()
    if cmd == 'brief':
        print('\n'.join(texte_brief(cartes, surcharges=sur)))
    elif cmd == 'liste':
        print(json.dumps(snapshot(cartes, sur), ensure_ascii=False, indent=1))
    elif cmd == 'maison':
        print(texte_contexte(cartes, '@maison', sur))
    else:
        sys.exit('usage : gestes.py brief|liste|maison [kanban.db]')
