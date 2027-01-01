"""QCM « À toi » : le travail laissé à Thibaud arrive en petites questions cliquables.

Un lot (« set ») est un fichier JSON posé par GONA dans `<profil>/refonte/qcm/sets/*.json` :

    {"id": "emploi-2026-12-12", "titre": "Recherche d'emploi", "card": "t_489d47b9", "board": "gona",
     "hook": ["/chemin/python", "/chemin/apply_answers.py"],        # facultatif : relancé après chaque réponse
     "items": [{"id": "q09-mail", "ordre": 10, "question": "…", "duree": "10 s",
                "choices": [{"id": "a", "label": "…", "reco": true},
                            {"id": "autre", "label": "Autre…", "other": true},
                            {"id": "prudent", "label": "Je ne sais pas : valeur prudente"}], …}]}

Seuls `id`, `ordre`, `question`, `duree`, `aide`, `apercu` (montage : vidéo/affiche sous cache/shorts-preview, canal, version, légende) et les choix (`id`, `label`, `reco`, `other`, `hint`) sont exposés à l'interface.
Le reste de l'item (effets sur les documents) n'est lu que par le hook.

Une réponse : (1) s'ajoute à `answers.jsonl` et à `refonte/loop/decisions.jsonl` (type `qcm`), (2) laisse un commentaire
sur la carte Kanban d'origine, (3) lance le hook en arrière-plan (sérialisé par verrou ; il relit toutes les réponses,
donc plusieurs lancements rapprochés restent corrects), (4) si cette réponse complète le lot, reprend la carte qui l'attend
(après la fin du hook : les pièces sont à jour avant que l'agent relise). Aucun envoi à un tiers. Bibliothèque standard seulement.

Déclenchement (20/12/2026, `declencheur.py`) : chaque réponse démarre aussi, une seule fois, la tâche précise validée :
mission bornée gpt5 déclarée dans l'item (`declenchement: {choix: {mode, titre, objectif, livrable, garde, …}}`), ou action
directe du lot (hook), ou reprise de la carte qui attend, ou mission générique pour un « oui » sans autre effet. Refus,
report : rien. Un lot dont un choix démarre une mission n'accepte la réponse que d'une session humaine (`humain=True`).

Reprise (une fois par attente) : seulement une carte `blocked`+`needs_input`, ou en `triage` à cause de `block_loop_detected`
needs_input, avec un responsable et sans événement d'état ensuite (voir `kanban_attente.py`). Pause, arrêt, autre sécurité,
dépendances non terminées, autre triage : rien n'est repris. Le signal de reprise est mémorisé dans `resume-<lot>.json`
(identifiant de l'événement d'attente) : rejouer la dernière réponse ne relance jamais deux fois la même attente.
"""
import fcntl
import json
import os
import re
import sqlite3
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import config
import declencheur
import kanban_attente
import veille_mail

PROFILE = Path(os.environ.get('GONA_PROFILE', str(config.PROFILE)))
QCM_DIR = Path(os.environ.get('GONA_QCM_DIR', str(PROFILE / 'refonte/qcm')))
DECISIONS = Path(os.environ.get('GONA_QCM_DECISIONS', str(PROFILE / 'refonte/loop/decisions.jsonl')))
MAX_AUTRE = 600
HERMES_PY = config.HERMES_SRC / 'venv/bin/python'
RESUME_HELPER = Path(__file__).with_name('qcm_reprise_triage.py')
HOOK_WAIT_S = 300            # attente maximale du hook avant la reprise
ATTENTE_PERIMEE_S = HOOK_WAIT_S + 120
BOARD_RE = re.compile(r'[a-z0-9][a-z0-9_-]{0,40}')
ID_RE = re.compile(r'[a-z0-9][a-z0-9_.-]{0,63}')
CARD_RE = re.compile(r't_[0-9a-f]{8}')
JOUR_RE = re.compile(r'\d{4}-\d{2}-\d{2}')
FUSEAU = ZoneInfo('Europe/Paris')   # la date d'échéance d'un report est un jour français


class QcmError(ValueError):
    """Refus d'une réponse : message en français simple (`str(e)`) + code court pour le journal serveur."""

    def __init__(self, msg, code='refus'):
        super().__init__(msg)
        self.code = str(code or 'refus')


def journaliser_refus(set_id, code, appareil='', item=''):
    """Journalise un refus côté serveur (heure, lot, code, appareil), sans le contenu de la réponse."""
    try:
        QCM_DIR.mkdir(parents=True, exist_ok=True)
        rec = {'ts': time.strftime('%Y-%m-%dT%H:%M:%S'), 'set': str(set_id or '')[:64], 'item': str(item or '')[:64],
               'code': str(code or 'refus')[:40], 'appareil': ' '.join(str(appareil or '').split())[:120]}
        with (QCM_DIR / 'refus.jsonl').open('a', encoding='utf-8') as f:
            f.write(json.dumps(rec, ensure_ascii=False) + '\n')
            f.flush()
            os.fsync(f.fileno())
    except OSError:
        pass


def _sets():
    out = []
    for p in sorted((QCM_DIR / 'sets').glob('*.json')):
        try:
            s = json.loads(p.read_text(encoding='utf-8'))
            if ID_RE.fullmatch(str(s.get('id', ''))) and isinstance(s.get('items'), list) and not s.get('ferme'):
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


def _complet(s):
    done = _answers()
    its = [i['id'] for i in s.get('items', []) if isinstance(i, dict) and ID_RE.fullmatch(str(i.get('id', '')))]
    return bool(its) and all((s['id'], i) in done for i in its)


def _public_choice(c):
    return {'id': c['id'], 'label': c['label'], 'reco': bool(c.get('reco')), 'other': bool(c.get('other')), 'hint': c.get('hint', '')}


APERCU_ROOT = (PROFILE / 'cache' / 'shorts-preview')


def _apercu(a):
    """Aperçu d'une fiche « À toi » : montage (vidéo + affiche + légendes par canal), texte autonome (LinkedIn, sans vidéo)
    avec son illustration jointe éventuelle (image 4:5 sous cache/shorts-preview).
    Chemins limités à cache/shorts-preview, jamais un chemin libre ; champs texte bornés."""
    if not isinstance(a, dict):
        return None
    def chemin(v, ext):
        try:
            p = Path(str(v)).resolve(strict=True)
            return str(p) if p.is_file() and p.suffix.lower() in ext and APERCU_ROOT.resolve() in p.parents else ''
        except (OSError, ValueError):
            return ''
    video = chemin(a.get('video'), ('.mp4',))
    image = chemin(a.get('image'), ('.png', '.jpg', '.jpeg'))          # illustration jointe (texte LinkedIn, 30/12/2026)
    texte = str(a.get('texte', '') or '')[:6000]
    legendes = []
    for x in (a.get('legendes') if isinstance(a.get('legendes'), list) else [])[:6]:
        if isinstance(x, dict) and str(x.get('texte', '')).strip():
            legendes.append({'canal': str(x.get('canal', ''))[:60], 'texte': str(x.get('texte', ''))[:4000]})
    if not video and not image and not texte and not legendes and not str(a.get('legende', '')).strip():
        return None
    horaires = {}
    if isinstance(a.get('horaires'), dict):
        horaires = {str(k)[:30]: str(v)[:20] for k, v in list(a['horaires'].items())[:6]}
    return {'video': video, 'affiche': chemin(a.get('affiche'), ('.jpg', '.jpeg', '.png')) if video else '',
            'image': image, 'image_legende': str(a.get('image_legende', ''))[:160] if image else '',
            'canal': str(a.get('canal', ''))[:60], 'version': str(a.get('version', ''))[:24],
            'legende': str(a.get('legende', ''))[:1200], 'titre': str(a.get('titre', ''))[:200],
            'texte': texte, 'legendes': legendes, 'horaires': horaires}


def _etat_hook(set_id):
    try:
        return json.loads((QCM_DIR / ('hook-%s.json' % set_id)).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _vue_declenche(set_id):
    try:
        return declencheur.vue(set_id, 6)
    except Exception:   # noqa: BLE001 — le suivi ne doit jamais casser l'écran
        return []


# -- état réel de la carte après une réponse (accusé visible dans « À toi ») ----------------------------------
LIBELLES_CARTE = {'running': 'en cours', 'ready': 'en file', 'todo': 'en attente', 'blocked': 'bloquée',
                  'triage': 'à qualifier', 'review': 'en contrôle', 'scheduled': 'reprise programmée',
                  'done': 'terminée', 'archived': 'arrêtée'}


def _etat_carte_suivi(board, card):
    """Lecture seule de la carte que la réponse devait relancer : {'titre', 'statut', 'libelle', 'suite'}.
    `suite` = prochaine étape annoncée par le dernier plan de l'agent (vide s'il n'y en a pas).
    Tolérant : base réduite (banc), absente ou illisible → {}. Jamais de question ni de motif brut ici."""
    path = _kanban_db(board or 'default')
    if not card or not Path(path).is_file():
        return {}
    c = None
    try:
        c = _ro(path)
        cols = {r[1] for r in c.execute('pragma table_info(tasks)')}
        if 'status' not in cols:
            return {}
        sel = [x for x in ('title', 'status', 'block_kind') if x in cols]
        row = c.execute('select %s from tasks where id=?' % ','.join(sel), (card,)).fetchone()
        if not row:
            return {}
        row = dict(zip(sel, row))
        statut = str(row.get('status') or '')
        titre = ' '.join(str(row.get('title') or '').split())[:90]
        libelle = LIBELLES_CARTE.get(statut, statut or 'état inconnu')
        if statut == 'blocked' and row.get('block_kind') == 'needs_input':
            libelle = 'bloquée · attend une nouvelle décision dans À toi'
        suite = ''
        try:
            ev = c.execute("select payload from task_events where task_id=? and kind='heartbeat' "
                           "and payload like ? order by id desc limit 1", (card, '%MC_PLAN_V1 %')).fetchone()
            if ev and ev[0]:
                note = str(json.loads(ev[0]).get('note') or '')
                if note.startswith('MC_PLAN_V1 '):
                    plan = json.loads(note[len('MC_PLAN_V1 '):])
                    suite = ' '.join(str(plan.get('next') or '').split())[:110]
        except (ValueError, TypeError, sqlite3.Error, KeyError):
            suite = ''
        return {'titre': titre, 'statut': statut, 'libelle': libelle, 'suite': suite}
    except (sqlite3.Error, OSError, ValueError):
        return {}
    finally:
        if c is not None:
            c.close()


def _reprises_recentes(done, limite=86400):
    """Accusés durables : lots dont la reprise a été tentée dans les dernières 24 h, **y compris rangés depuis**.
    Un lot répondu est fermé par le balayage ~40 s après la réponse (cas normal d'une reprise réussie) : `_sets()`
    l'exclut, donc on repart des fichiers `resume-<lot>.json` (les plus récents d'abord, lecture bornée)."""
    out, lus = [], 0
    try:
        fichiers = sorted((QCM_DIR).glob('resume-*.json'), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return out
    for p in fichiers:
        try:
            if p.stat().st_mtime < time.time() - limite:
                break
        except OSError:
            continue
        sid = p.name[len('resume-'):-len('.json')]
        if not ID_RE.fullmatch(sid) or lus >= 12:
            continue
        lus += 1
        rep_vue = _vue_reprise(sid)
        if not rep_vue or not isinstance(rep_vue.get('ts'), (int, float)):
            continue
        if time.time() - float(rep_vue['ts']) > limite:
            continue
        try:
            s = json.loads((QCM_DIR / 'sets' / (sid + '.json')).read_text(encoding='utf-8'))
            if not isinstance(s, dict):
                s = {}
        except (OSError, ValueError):
            s = {}
        derniere = None
        for i in sorted((x for x in s.get('items') or [] if isinstance(x, dict)), key=lambda x: (x.get('ordre', 0), str(x.get('id')))):
            rep = done.get((sid, i.get('id')))
            if rep and (derniere is None or str(rep.get('ts') or '') >= str(derniere[0])):
                label = next((c.get('label') for c in i.get('choices') or [] if c.get('id') == rep.get('choice')), 'Réponse enregistrée')
                derniere = (str(rep.get('ts') or ''), label)
        out.append({'set': sid, 'titre': s.get('titre') or sid, 'card': (_lire_reprise(sid).get('card') or s.get('card')),
                    'board': s.get('board') or 'default', 'etat': rep_vue.get('etat') or '',
                    'msg': rep_vue.get('msg') or '', 'ts': rep_vue.get('ts'),
                    'reponse': derniere[1] if derniere else '', 'repondu': derniere[0] if derniere else ''})
    out.sort(key=lambda x: -(float(x.get('ts') or 0)))
    return out


def aujourd_hui():
    """Jour de référence en France. Les tests d'horloge remplacent `_maintenant`."""
    return _maintenant().date()


def _maintenant():
    """Point d'entrée unique de l'horloge des reports (jours, fuseau Europe/Paris)."""
    return datetime.now(FUSEAU)


def _reports_path():
    return QCM_DIR / 'reports.json'


def _lire_reports():
    """Reports connus : {'lot/item': 'AAAA-MM-JJ'} (date de réapparition). Lecture tolérante."""
    try:
        d = json.loads(_reports_path().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    if not isinstance(d, dict):
        return {}
    return {k: v for k, v in d.items()
            if isinstance(k, str) and '/' in k and isinstance(v, str) and JOUR_RE.fullmatch(v)}


def _reports_actifs():
    """Reports encore en cours : la date de réapparition est strictement après aujourd'hui."""
    jour = _maintenant().date().isoformat()
    return {k: v for k, v in _lire_reports().items() if v > jour}


def _ecrire_reports(d):
    QCM_DIR.mkdir(parents=True, exist_ok=True)
    tmp = _reports_path().with_suffix('.json.tmp')
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, _reports_path())


def report(set_id, item_id, date_iso, sync=False):
    """Reporte une question jusqu'au jour `date_iso` (futur) : elle disparaît de la liste, des compteurs,
    de la pastille et des alertes, puis revient le matin de `date_iso` si elle attend encore.
    `sync=True` : report venu d'un ancien stockage local du navigateur. Il ne remplace jamais un report
    déjà enregistré (il ne peut que créer l'absence de report)."""
    if not (isinstance(set_id, str) and ID_RE.fullmatch(set_id) and isinstance(item_id, str) and ID_RE.fullmatch(item_id)):
        raise QcmError('Report invalide.', 'report_invalide')
    if not isinstance(date_iso, str) or not JOUR_RE.fullmatch(date_iso):
        raise QcmError('Date de report invalide.', 'report_invalide')
    try:
        jour_voulu = datetime.strptime(date_iso, '%Y-%m-%d').date()
    except ValueError:
        raise QcmError('Date de report invalide.', 'report_invalide')
    if not isinstance(sync, bool):
        raise QcmError('Report invalide.', 'report_invalide')
    aujourd = _maintenant().date()
    if jour_voulu <= aujourd:
        if sync:
            return {'ok': True, 'set': set_id, 'item': item_id, 'date': date_iso, 'ignore': True}
        raise QcmError('Choisis une date après aujourd’hui.', 'report_invalide')
    cle = '%s/%s' % (set_id, item_id)
    with _verrou():
        s = next((x for x in _sets() if x['id'] == set_id), None)
        item = next((i for i in (s or {}).get('items', []) if isinstance(i, dict) and i.get('id') == item_id), None)
        if not item:
            raise QcmError('Cette question n’est plus ouverte.', 'question_inconnue')
        if (set_id, item_id) in _answers():
            raise QcmError('Cette question est déjà répondue.', 'question_inconnue')
        d = {k: v for k, v in _lire_reports().items() if v > aujourd.isoformat()}
        if sync and cle in d:
            # Ancien report local d'un autre appareil : il ne raccourcit jamais le report enregistré ;
            # une date plus lointaine (choix plus récent sur cet appareil) le prolonge.
            if date_iso <= d[cle]:
                return {'ok': True, 'set': set_id, 'item': item_id, 'date': d[cle], 'conserve': True}
        d[cle] = date_iso
        _ecrire_reports(d)
    return {'ok': True, 'set': set_id, 'item': item_id, 'date': date_iso}


def snapshot():
    """Questions en attente (ordre du lot, puis `ordre`) et compteurs par lot.
    Les questions reportées à une date future sont absentes : ni liste, ni compteur, ni pastille, ni alerte."""
    done = _answers()
    anciens = set()
    mails = veille_mail.index(PROFILE, anciens)
    items, lots, historique = [], [], []
    actifs = _reports_actifs()
    reprises = _reprises_recentes(done)   # y compris les lots déjà rangés (reprise réussie)
    for s in _sets():
        # L’ancienne demande de reformulation est remplacée par l’éditeur, sans répondre ni effacer le lot.
        if s.get('card') in anciens and s.get('origine') == 'carte' and len(s['items']) == 1 and (
                s['items'][0].get('question', '').startswith('Que faut-il modifier dans le mail')):
            continue
        its = sorted((i for i in s['items'] if isinstance(i, dict) and ID_RE.fullmatch(str(i.get('id', '')))),
                     key=lambda i: (i.get('ordre', 0), i['id']))
        reste = [i for i in its if (s['id'], i['id']) not in done or (
            (s['id'], i['id']) in mails and done[s['id'], i['id']]['choice'] == 'modif')]
        visibles = [i for i in reste if '%s/%s' % (s['id'], i['id']) not in actifs]
        rep_vue = _vue_reprise(s['id'])
        lots.append({'id': s['id'], 'titre': s.get('titre', s['id']), 'card': s.get('card'),
                     'total': len(its), 'repondues': len(its) - len(reste), 'maj': _etat_hook(s['id']),
                     'reprise': rep_vue, 'declenche': _vue_declenche(s['id'])})
        for i in its:
            rep = done.get((s['id'], i['id']))
            if rep:
                # Jamais de texte libre ni de détail technique dans l’historique.
                label = next((c['label'] for c in i['choices'] if c['id'] == rep.get('choice')), 'Réponse enregistrée')
                historique.append({'ts': rep.get('ts', ''), 'question': i['question'], 'label': label})
        for pos, i in enumerate(visibles, 1):
            items.append({'set': s['id'], 'id': i['id'], 'ordre': i.get('ordre', 0), 'titre': s.get('titre', s['id']),
                          'card': s.get('card'), 'question': i['question'], 'aide': i.get('aide', ''),
                          'genre': s.get('genre', ''), 'origine': s.get('origine', ''),
                          'echeance': i.get('echeance') or s.get('echeance', ''),
                          'duree': i.get('duree', '20 s'), 'num': i.get('num', ''),
                          'apercu': _apercu(i.get('apercu')),
                          **({'mail': mails[s['id'], i['id']]} if (s['id'], i['id']) in mails else {}),
                          'choices': [_public_choice(c) for c in i['choices']],
                          'position': pos, 'total': len(visibles)})
    try:
        suivi = declencheur.vue(None, 8)
    except Exception:   # noqa: BLE001
        suivi = []
    reprises.sort(key=lambda x: -(float(x.get('ts') or 0)))
    gardees = []
    for x in reprises[:12]:   # état réel lu pour les dernières réponses seulement (lecture Kanban bornée)
        b = x.pop('board')
        carte = _etat_carte_suivi(b, x.get('card')) if x.get('card') else {}
        # Lot sans carte, ou carte déjà terminée/arrêtée (compte rendu, veille, lettre) : aucune reprise n'était due,
        # donc aucune ligne « ta réponse » dans À toi.
        if not carte or (x.get('etat') == 'ignoree' and carte.get('statut') in ('done', 'archived')):
            continue
        x['carte'] = carte
        x['titre'] = carte.get('titre') or x.get('titre') or x['set']
        gardees.append(x)
        if len(gardees) >= 5:
            break
    return {'items': items, 'lots': lots, 'declenchements': suivi, 'reprises': gardees,
            'historique': sorted(historique, key=lambda x: str(x['ts']), reverse=True)[:30]}


def _cli(*args):
    cmd = [config.HERMES_CLI, '-p', config.PROFILE_NAME, 'kanban'] + list(args)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=25)
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout)[-200:])


def _lancer_hook(s):
    """Lance le hook du lot ; renvoie le processus (ou None si le lot n'a pas de hook)."""
    hook = s.get('hook')
    if not (isinstance(hook, list) and hook and all(isinstance(x, str) for x in hook)):
        return None
    log = QCM_DIR / ('hook-%s.log' % s['id'])
    with open(log, 'ab') as lf:
        return subprocess.Popen(hook, stdout=lf, stderr=lf, stdin=subprocess.DEVNULL, start_new_session=True, cwd=str(QCM_DIR))


# -- reprise de la carte qui attend le lot ----------------------------------------------------------------------
def _kanban_db(board):
    """kanban.db du board (même règle que le serveur : `default` = kanban.db, sinon kanban/boards/<board>/)."""
    if board == 'default':
        return config.KANBAN_DB
    return config.KANBAN_DB.parent / 'kanban' / 'boards' / board / 'kanban.db'


def _ro(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=5)


def _diag(board, card):
    path = _kanban_db(board)
    if not Path(path).is_file():
        return {'mode': None, 'event': None, 'status': None, 'why': 'board Kanban introuvable'}
    try:
        c = _ro(path)
        try:
            return kanban_attente.diagnostic(c, card)
        finally:
            c.close()
    except sqlite3.Error as e:
        return {'mode': None, 'event': None, 'status': None, 'why': 'base Kanban illisible (%s)' % str(e)[:80]}


def _diag_geste(board, card):
    """Geste de Thibaud en attente : carte `blocked` + `block_kind=capability` venant de ce blocage (voir kanban_attente)."""
    path = _kanban_db(board)
    if not Path(path).is_file():
        return {'mode': None, 'event': None, 'status': None, 'why': 'board Kanban introuvable'}
    try:
        c = _ro(path)
        try:
            return kanban_attente.diagnostic_geste(c, card)
        finally:
            c.close()
    except sqlite3.Error as e:
        return {'mode': None, 'event': None, 'status': None, 'why': 'base Kanban illisible (%s)' % str(e)[:80]}


def _genre_geste(s):
    """Vrai si le lot est une question « geste » ou « publication » (action validée qui attend un geste de Thibaud)."""
    if str(s.get('genre') or '') in ('geste', 'publication'):
        return True
    try:
        import atoi
        for v in atoi._liens().values():
            if v.get('lot') == s.get('id') and v.get('genre') in ('geste', 'publication'):
                return True
    except Exception:   # noqa: BLE001 — un lien illisible ne change pas le cours de la reprise
        return False
    return False


def _garde_geste(board, card):
    """Motif court si la carte ne doit JAMAIS repartir par un lot « geste » (arrêt humain ou verrou de sécurité), sinon ''."""
    try:
        import atoi
        path = _kanban_db(board)
        c = _ro(path)
        try:
            if atoi.verrou_securite(c, card):
                return 'arrêt de sécurité inscrit sur cette carte'
            if kanban_attente.arret_humain(c, card):
                return 'arrêt humain inscrit sur cette carte'
        finally:
            c.close()
    except (sqlite3.Error, OSError):
        return 'vérification des arrêts impossible'
    return ''


def _reprendre_geste(s, card, board):
    """Lot « geste » : « Oui » (geste fait) ou « Autre » (texte transmis) reprend la carte bloquée `capability` ;
    « Non » l'arrête proprement (commentaire + archive). Jamais pour un arrêt humain ni un verrou de sécurité.
    Rend l'état noté, ou None si ce lot n'est pas un lot « geste »."""
    if not _genre_geste(s):
        return None
    sid = s['id']
    answers = _answers()
    ans, ts = None, ''
    for it in s.get('items', []):
        if not isinstance(it, dict):
            continue
        a = answers.get((sid, it.get('id')))
        if a and str(a.get('ts') or '') >= ts:
            ans, ts = a, str(a.get('ts') or '')
    if not ans:
        return _noter_reprise(sid, 'ignoree', 'Aucune réponse enregistrée pour ce lot : la carte reste en attente.', card)
    garde = _garde_geste(board, card)
    if garde:
        return _noter_reprise(sid, 'ignoree', 'Carte non reprise : %s.' % garde, card)
    d = _diag_geste(board, card)
    if d['mode'] is None:
        return _noter_reprise(sid, 'ignoree', 'Carte non reprise : %s.' % d['why'], card)
    if d['event'] in _lire_reprise(sid).get('faits', []):
        return _noter_reprise(sid, 'faite', 'Ce geste a déjà été traité : rien de plus à faire.', card)
    choix = str(ans.get('choice') or '')
    if choix in ('non', 'no', 'refus'):
        try:
            _cli('--board', board, 'comment', card, '--author', 'mission-control',
                 'Action arrêtée proprement : Thibaud a répondu « Non » dans À toi. Aucune action ne sera faite.')
        except Exception:   # simple trace ; l'arrêt ne dépend pas d'elle
            pass
        try:
            _cli('--board', board, 'archive', card)
        except (RuntimeError, OSError, subprocess.SubprocessError) as e:
            return _noter_reprise(sid, 'echec', 'Arrêt non fait : %s' % str(e)[:160], card)
        apres = _diag(board, card)
        if apres['status'] == 'blocked':
            return _noter_reprise(sid, 'echec', 'Arrêt demandé mais la carte est encore bloquée.', card)
        return _noter_reprise(sid, 'faite', 'Action arrêtée : la carte est archivée.', card, d['event'])
    raison = ('Geste fait par Thibaud dans À toi' if choix == 'oui'
              else 'Réponse de Thibaud dans À toi (texte transmis)')
    try:
        _cli('--board', board, 'comment', card, '--author', 'mission-control',
             'Geste de Thibaud pris en compte dans À toi (%s) : la carte repart.'
             % ('Oui, c’est fait' if choix == 'oui' else 'réponse libre'))
    except Exception:   # simple trace ; la reprise ne dépend pas d'elle
        pass
    try:
        _cli('--board', board, 'unblock', card, '--reason', raison)
    except (RuntimeError, OSError, subprocess.SubprocessError) as e:
        apres = _diag_geste(board, card)
        if apres['mode'] is None and apres['status'] not in ('blocked', 'triage', None):
            return _noter_reprise(sid, 'faite', 'La carte avait déjà repris (statut %s).' % apres['status'], card, d['event'])
        return _noter_reprise(sid, 'echec', 'Reprise non faite : %s' % str(e)[:160], card)
    apres = _diag(board, card)
    if apres['status'] in ('blocked', 'triage', None) and apres['event'] == d['event']:
        return _noter_reprise(sid, 'echec', 'Reprise demandée mais la carte n’a pas bougé (statut %s).' % apres['status'], card)
    msg = ('La carte repart avec ta réponse.' if apres['status'] in ('ready', 'running')
           else 'Réponse transmise ; la carte repartira quand ses dépendances seront terminées.')
    return _noter_reprise(sid, 'faite', msg, card, d['event'])


def _fichier_reprise(set_id):
    return QCM_DIR / ('resume-%s.json' % set_id)


def _lire_reprise(set_id):
    try:
        r = json.loads(_fichier_reprise(set_id).read_text(encoding='utf-8'))
        return r if isinstance(r, dict) else {}
    except (OSError, ValueError):
        return {}


def _noter_reprise(set_id, etat, msg, card=None, fait=None):
    """Écrit l'état de la reprise (remplacement atomique). `faits` garde les attentes déjà reprises : jamais deux fois."""
    prev = _lire_reprise(set_id)
    faits = [x for x in prev.get('faits', []) if isinstance(x, int)]
    if fait is not None and fait not in faits:
        faits.append(fait)
    rec = {'etat': etat, 'msg': msg, 'card': card or prev.get('card'), 'ts': time.time(), 'faits': faits[-20:]}
    tmp = _fichier_reprise(set_id).with_suffix('.tmp')
    tmp.write_text(json.dumps(rec, ensure_ascii=False), encoding='utf-8')
    os.replace(tmp, _fichier_reprise(set_id))
    return rec


def _vue_reprise(set_id):
    """État montré à l'interface : etat ∈ planifiee | faite | ignoree | echec ; une attente trop longue devient `echec`."""
    r = _lire_reprise(set_id)
    if not r.get('etat'):
        return None
    etat, msg = r['etat'], r.get('msg', '')
    if etat == 'planifiee' and time.time() - float(r.get('ts') or 0) > ATTENTE_PERIMEE_S:
        etat, msg = 'echec', 'La reprise a été interrompue avant la fin de la mise à jour des documents.'
    return {'etat': etat, 'msg': msg, 'ts': r.get('ts')}


def _helper_triage(board, card, event):
    env = {k: v for k, v in os.environ.items() if not k.startswith('HERMES_KANBAN') and k != 'HERMES_DELEGATED_CHILD_CONTEXT'}
    env.update(HERMES_HOME=str(PROFILE), PYTHONPATH=str(config.HERMES_SRC))
    r = subprocess.run([str(HERMES_PY), str(RESUME_HELPER), str(_kanban_db(board)), card, str(event)],
                       capture_output=True, text=True, timeout=40, env=env, cwd=str(RESUME_HELPER.parent))
    if r.returncode:
        try:
            raise RuntimeError(json.loads((r.stdout or '{}').strip().splitlines()[-1]).get('error') or 'refusé')
        except (ValueError, IndexError):
            raise RuntimeError((r.stderr or r.stdout or 'refusé')[-200:])


def _reprendre_verrouille(s):
    """Reprend la carte du lot `s` si, et seulement si, elle attend exactement ces réponses. Appelé sous le verrou du lot."""
    sid, card, board = s['id'], s.get('card'), s.get('board') or 'default'
    if not _complet(s):
        return {'etat': 'ignoree', 'msg': 'Le lot n’est pas complet : la carte attend encore des réponses.'}
    if not (CARD_RE.fullmatch(str(card or '')) and BOARD_RE.fullmatch(str(board))):
        return _noter_reprise(sid, 'ignoree', 'Ce lot n’est lié à aucune carte à reprendre.')
    d = _diag(board, card)
    if d['mode'] is None and _lire_reprise(sid).get('etat') == 'faite' and d['status'] in ('ready', 'running', 'review', 'scheduled'):
        # Carte déjà repartie après cette réponse (double clic, balayage, bouton resté ouvert) : l'accusé « faite »
        # reste vrai, on ne le dégrade pas en « pas reprise » (incident Sunset 01/01/2027, t_fadbd0f9).
        return {'etat': 'faite', 'msg': 'La carte a déjà repris : rien de plus à faire.', 'ts': _lire_reprise(sid).get('ts')}
    if d['mode'] is None:
        g = _reprendre_geste(s, card, board)
        if g is not None:
            return g
        st = d['status']
        if st == 'running':
            return _noter_reprise(sid, 'ignoree', 'Ta réponse est enregistrée. La carte est encore en cours : '
                                  'la reprise sera vérifiée dès qu’elle se mettra en attente.', card)
        if st in ('ready', 'todo'):
            return _noter_reprise(sid, 'ignoree', 'Ta réponse est enregistrée. La carte est en file : '
                                  'la reprise sera vérifiée dès qu’elle se mettra en attente.', card)
        if st == 'done':
            return _noter_reprise(sid, 'ignoree', 'Ta réponse est enregistrée. La carte est déjà terminée : '
                                  'il n’y a rien à relancer.', card)
        return _noter_reprise(sid, 'ignoree', 'Carte non reprise : %s.' % d['why'], card)
    garde = _garde_geste(board, card)
    if garde:
        return _noter_reprise(sid, 'ignoree', 'Carte non reprise : %s.' % garde, card)
    if d['event'] in _lire_reprise(sid).get('faits', []):
        return _noter_reprise(sid, 'faite', 'Cette attente a déjà été reprise : rien de plus à faire.', card)
    try:
        _cli('--board', board, 'comment', card, '--author', 'mission-control',
             'Lot QCM « %s » complet : reprise automatique de la carte.' % str(s.get('titre', sid))[:120])
    except Exception:    # simple trace ; la reprise ne dépend pas d'elle
        pass
    try:
        if d['mode'] == 'blocked':
            _cli('--board', board, 'unblock', card, '--reason', 'Lot QCM complet : réponses de Thibaud enregistrées')
        else:
            _helper_triage(board, card, d['event'])
    except (RuntimeError, OSError, subprocess.SubprocessError) as e:
        apres = _diag(board, card)
        if apres['mode'] is None and apres['status'] not in ('blocked', 'triage', None):
            # perdu une course : quelqu'un a déjà relancé la carte
            return _noter_reprise(sid, 'faite', 'La carte avait déjà repris (statut %s).' % apres['status'], card, d['event'])
        return _noter_reprise(sid, 'echec', 'Reprise non faite : %s' % str(e)[:160], card)
    apres = _diag(board, card)
    if apres['status'] in ('blocked', 'triage', None) and apres['event'] == d['event']:
        return _noter_reprise(sid, 'echec', 'Reprise demandée mais la carte n’a pas bougé (statut %s).' % apres['status'], card)
    msg = ('La carte repart avec tes réponses.' if apres['status'] in ('ready', 'running')
           else 'Réponses transmises ; la carte repartira quand ses dépendances seront terminées.')
    return _noter_reprise(sid, 'faite', msg, card, d['event'])


def _suite_hook(set_id, proc):
    """Attend la fin du hook (pièces à jour) puis reprend. Fil de fond : ne lève jamais."""
    try:
        try:
            rc = proc.wait(timeout=HOOK_WAIT_S)
        except subprocess.TimeoutExpired:
            rc = None
        with _verrou():
            s = next((x for x in _sets() if x['id'] == set_id), None)
            if s is None:
                return
            if rc != 0:
                _noter_reprise(set_id, 'echec', 'Mise à jour des documents %s : la carte n’est pas relancée.'
                               % ('trop longue' if rc is None else 'en échec (code %s)' % rc), s.get('card'))
            else:
                _reprendre_verrouille(s)
    except Exception as e:   # noqa: BLE001 — l'état doit rester lisible
        try:
            _noter_reprise(set_id, 'echec', 'Reprise interrompue : %s' % str(e)[:160])
        except OSError:
            pass


def _planifier(set_id, proc):
    threading.Thread(target=_suite_hook, args=(set_id, proc), daemon=True, name='qcm-reprise-' + set_id).start()


class _verrou:
    def __enter__(self):
        QCM_DIR.mkdir(parents=True, exist_ok=True)
        self.f = open(QCM_DIR / '.lock', 'w')
        fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        self.f.close()


def _finaliser(s, proc):
    """Après le hook (déjà lancé) : planifie la reprise, ou la fait tout de suite si le lot n'a pas de hook."""
    if proc is not None:
        rec = _noter_reprise(s['id'], 'planifiee', 'Mise à jour des documents, puis reprise de la carte.', s.get('card'))
        _planifier(s['id'], proc)
        return {'etat': rec['etat'], 'msg': rec['msg']}
    rec = _reprendre_verrouille(s)
    return {'etat': rec['etat'], 'msg': rec['msg']}


def reprendre(set_id):
    """Relance manuelle (bouton) : mêmes règles et même garde d'idempotence que la reprise automatique."""
    if not ID_RE.fullmatch(str(set_id)):
        raise QcmError('Lot invalide')
    with _verrou():
        s = next((x for x in _sets() if x['id'] == set_id), None)
        if not s:
            raise QcmError('Lot inconnu')
        if not _complet(s):
            raise QcmError('Le lot n’est pas complet')
        return {'ok': True, 'set': set_id, 'reprise': _finaliser(s, _lancer_hook(s))}


def answer(set_id, item_id, choice_id, other=None, comment=True, run_hook=True, resume=True, humain=True, appareil='', version=None):
    """Répond à une question. Un refus lève QcmError (message simple + code) et laisse une trace dans refus.jsonl
    (heure, lot, code, appareil), jamais le contenu de la réponse."""
    try:
        return _answer(set_id, item_id, choice_id, other=other, comment=comment, run_hook=run_hook, resume=resume, humain=humain, version=version)
    except QcmError as e:
        journaliser_refus(set_id if ID_RE.fullmatch(str(set_id or '')) else '', getattr(e, 'code', 'refus'), appareil,
                          item_id if ID_RE.fullmatch(str(item_id or '')) else '')
        raise


def _answer(set_id, item_id, choice_id, other=None, comment=True, run_hook=True, resume=True, humain=True, version=None):
    if not (ID_RE.fullmatch(str(set_id)) and ID_RE.fullmatch(str(item_id)) and ID_RE.fullmatch(str(choice_id))):
        raise QcmError('Réponse invalide', 'reponse_invalide')
    reprise = None
    with _verrou():
        s = next((x for x in _sets() if x['id'] == set_id), None)
        it = next((i for i in (s or {}).get('items', []) if isinstance(i, dict) and i.get('id') == item_id), None)
        if not s or not it:
            raise QcmError('Cette question n’est plus ouverte (liste périmée ?).', 'question_inconnue')
        ch = next((c for c in it['choices'] if c['id'] == choice_id), None)
        if not ch:
            raise QcmError('Choix inconnu', 'choix_inconnu')
        txt = None
        if ch.get('other'):
            txt = ' '.join(str(other or '').split())
            if not txt:
                raise QcmError('Écris ta réponse (%d caractères max)' % MAX_AUTRE, 'texte_vide')
            if len(txt) > MAX_AUTRE or '[' in txt or ']' in txt:
                raise QcmError('Réponse trop longue (%d caractères max) ou avec crochets' % MAX_AUTRE, 'texte_invalide')
            if it.get('other_re') and not re.fullmatch(it['other_re'], txt):
                raise QcmError(str(it.get('other_err') or 'Format de réponse invalide')[:120], 'format_invalide')
        card = s.get('card')
        hook = s.get('hook')
        carte_attend = False
        if not (isinstance(hook, list) and hook) and CARD_RE.fullmatch(str(card or '')) and BOARD_RE.fullmatch(str(s.get('board') or 'default')):
            carte_attend = _diag(s.get('board') or 'default', card)['mode'] is not None
        if not humain and declencheur.spec_qcm(s, it, choice_id, carte_attend).get('mode') == 'mission':
            raise QcmError('Cette validation lance une tâche : elle est réservée à Thibaud (session humaine).', 'reserve_thibaud')
        answers = _answers()
        prev = answers.get((set_id, item_id))
        if set_id.startswith('veille-') and item_id.startswith('o-'):
            mail = veille_mail.index(PROFILE).get((set_id, item_id))
            if not humain:
                raise QcmError('Décision réservée à Thibaud.', 'reserve_thibaud')
            if prev and prev.get('choice') in ('oui', 'non'):
                raise QcmError('Décision déjà enregistrée.')
            if choice_id == 'oui' and (mail or version or 'Oui, envoyer' in ch['label']):
                try:
                    etat = veille_mail.dossier(PROFILE, QCM_DIR, mail, answers)
                except veille_mail.Refus as e:
                    raise QcmError(str(e)) from e
                if version != etat['version'] or (etat['set'], etat['item']) != (set_id, item_id):
                    raise QcmError('Ouvre le mail et relis sa dernière version avant de valider.')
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
        proc = _lancer_hook(s) if run_hook else None
        lance = proc is not None
        try:
            decl = declencheur.apres_reponse_qcm(s, it, ch, txt or '', proc, carte_attend)
        except Exception as e:   # noqa: BLE001 — la réponse est enregistrée ; le balayage reprend le lancement
            decl = {'etat': 'echec', 'msg': 'Lancement non fait (repris automatiquement) : %s' % str(e)[:120]}
        if resume and _complet(s):
            try:
                reprise = _finaliser(s, proc)
            except Exception as e:   # noqa: BLE001 — la réponse est déjà enregistrée
                reprise = {'etat': 'echec', 'msg': 'Reprise non faite : %s' % str(e)[:160]}
    return {'ok': True, 'set': set_id, 'item': item_id, 'choice': choice_id, 'replaced': bool(prev),
            'hook': lance, 'note': note, 'reprise': reprise, 'declenchement': decl, 'restant': sum(1 for x in snapshot()['items'] if x['set'] == set_id)}
