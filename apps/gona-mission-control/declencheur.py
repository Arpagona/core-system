"""Déclencheur « À toi » : toute validation de Thibaud démarre tout de suite la tâche correspondante.

Règle permanente (Thibaud, 20/12/2026) : valider dans « À toi » ne fait pas qu'enregistrer une réponse ; la tâche précise
validée démarre immédiatement, une seule fois, avec la portée exacte du choix.

Familles et effet (voir `DECLENCHEMENT.md`) :
  qcm        lot QCM : action directe du lot (hook, inchangée) OU mission bornée gpt5 déclarée dans l'item
             (`declenchement`), OU reprise de la carte qui attend (qcm.py, inchangée), OU mission générique
             si rien d'autre ne démarre (oui sans effet déclaré).
  gate       carte Kanban en attente : « oui/non » relance déjà la carte (gate.py) ; ici seulement la trace.
  ask        proposition acceptée (ask.py) : action créée + mission bornée gpt5 (l'action est mise « bloquée » côté boucle
             pour éviter tout second lancement).
  report     décision d'un compte rendu (oui / réponse libre) : mission bornée de suite ; « non » : rien.

Garanties :
  - UNE fois : clé d'idempotence = famille + lot + question + choix + précision + version (empreinte). Un double clic, un
    rejeu ou une reprise ne créent jamais deux cartes (clé Kanban `--idempotency-key` + registre local sous verrou).
  - DERNIÈRE décision avant l'effet : la carte lancée contient une commande de garde (`declencheur.py verifier CLÉ`) à
    exécuter juste avant tout effet externe ; refus, report, révocation ou version modifiée => la garde échoue.
  - Refus / report / « plus tard » : rien ne démarre. Révocation d'un oui : carte non démarrée archivée, carte en cours
    commentée (la garde l'arrête), carte terminée commentée (rien n'est défait).
  - « Modifier » = correction seulement : la mission ne fait que corriger et re-soumettre dans « À toi ».
  - Validation réservée à Thibaud : refus si la réponse ne vient pas d'une session humaine (jeton d'agent seul).
  - Reprise sûre : registre `refonte/declenchements/ledger.jsonl` ; `balayer()` reprend les lancements interrompus ou
    en échec (3 essais) et les réponses enregistrées sans suite, mais jamais les réponses antérieures au 1er démarrage
    (`actif-depuis.json`) : on ne rejoue pas le passé.
Bibliothèque standard seulement. L'effet externe (création de carte) passe par `creer_carte`, remplaçable en test.
"""
import fcntl
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import config

PROFILE = Path(os.environ.get('GONA_PROFILE', str(config.PROFILE)))
REEL_QCM_DIR = PROFILE / 'refonte/qcm'
LEDGER = 'ledger.jsonl'
ACTIF = 'actif-depuis.json'
BOARD_DEFAUT = os.environ.get('GONA_DECLENCHEMENT_BOARD', 'gona')
ASSIGNEE = 'gpt5'
TENANT = 'arpagona'
# Toute mission de fond créée par le déclencheur est exécutée par DeepSeek. Astra 6.3 garde le pilotage,
# les décisions et la vérification finale du livrable ; Qwen3.8 local reste le secours.
WORKER_MODEL = 'deepseek-v4.1-flash'
WORKER_PROVIDER = 'opencode-go'
MAX_ESSAIS = 3
HOOK_WAIT_S = 300
SCRIPT = Path(__file__).resolve()
CARD_RE = re.compile(r't_[0-9a-f]{8,32}')
BOARD_RE = re.compile(r'[a-z0-9][a-z0-9_-]{0,40}')

POSITIFS = {'oui', 'envoi', 'publier', 'valider', 'lancer', 'go', 'accept', 'accepter'}
NEGATIFS = {'non', 'no', 'refuse', 'refus', 'retirer', 'plus_tard', 'plus-tard', 'report', 'reporter', 'attendre', 'apres',
            'reserve', 'verifier', 'passer'}
CORRECTIONS = {'modif', 'ajuster', 'corriger', 'prix'}
ACTIFS = ('lance', 'planifie')


class DeclencheurError(ValueError):
    pass


# -- registre ----------------------------------------------------------------------------------------------------
_forcer = {'dir': None}


def _dir():
    """Dossier du registre : à côté du lot QCM actif (un banc ou un test ne touche jamais le registre réel)."""
    if _forcer['dir'] is not None:
        return Path(_forcer['dir'])
    e = os.environ.get('GONA_DECLENCHEMENTS_DIR')
    if e:
        return Path(e)
    if os.environ.get('GONA_MISSIONS_DIR'):      # banc ask.py isolé : jamais le registre réel
        return Path(os.environ['GONA_MISSIONS_DIR']).parent / 'declenchements-test'
    import qcm
    return qcm.QCM_DIR.parent / 'declenchements'


def factice():
    """Sans effet externe : tests, bancs et bacs à sable (QCM isolé, GONA_MISSIONS_DIR, ou GONA_DECLENCHEMENT_FACTICE=1).
    Les cartes sont alors simulées dans le registre ; GONA_DECLENCHEMENT_REEL=1 force le réel (essai de bout en bout)."""
    if os.environ.get('GONA_DECLENCHEMENT_REEL') == '1':
        return False
    if os.environ.get('GONA_DECLENCHEMENT_FACTICE') == '1' or os.environ.get('GONA_MISSIONS_DIR'):
        return True
    import qcm
    return Path(qcm.QCM_DIR) != REEL_QCM_DIR


class _flock:
    def __enter__(self):
        d = _dir()
        d.mkdir(parents=True, exist_ok=True)
        self.f = open(d / '.lock', 'w')
        fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        self.f.close()


_rl = threading.RLock()
_etat = {'n': 0, 'v': None}


class verrou:
    """Verrou réentrant (fil + processus). Ordre unique : verrou du lot QCM (qcm._verrou) PUIS ce verrou."""
    def __enter__(self):
        _rl.acquire()
        try:
            if _etat['n'] == 0:
                _etat['v'] = _flock().__enter__()
            _etat['n'] += 1
        except BaseException:
            _rl.release()
            raise
        return self

    def __exit__(self, *a):
        _etat['n'] -= 1
        if _etat['n'] == 0:
            _etat['v'].__exit__()
        _rl.release()


def maintenant():
    return time.strftime('%Y-%m-%dT%H:%M:%S')


def _lire_registre():
    f = _dir() / LEDGER
    out = []
    if f.exists():
        for line in f.read_text(encoding='utf-8').splitlines():
            try:
                r = json.loads(line)
                if isinstance(r, dict) and r.get('base'):
                    out.append(r)
            except ValueError:
                continue
    return out


def _noter(**rec):
    rec = dict({'ts': maintenant()}, **rec)
    _dir().mkdir(parents=True, exist_ok=True)
    with (_dir() / LEDGER).open('a', encoding='utf-8') as f:
        f.write(json.dumps(rec, ensure_ascii=False) + '\n')
        f.flush()
        os.fsync(f.fileno())
    return rec


def dernier_par_base(reg=None):
    """Dernier événement de chaque base (une base = une décision précise : lot, question, choix, précision, version)."""
    res = {}
    for r in (reg if reg is not None else _lire_registre()):
        res[r['base']] = r
    return res


def actif_depuis():
    """Horodatage du premier démarrage : les réponses antérieures ne sont jamais rejouées."""
    f = _dir() / ACTIF
    try:
        return json.loads(f.read_text(encoding='utf-8'))['ts']
    except (OSError, ValueError, KeyError):
        _dir().mkdir(parents=True, exist_ok=True)
        ts = maintenant()
        tmp = f.with_suffix('.tmp')
        tmp.write_text(json.dumps({'ts': ts}), encoding='utf-8')
        os.replace(tmp, f)
        return ts


# -- empreinte et décision ---------------------------------------------------------------------------------------
def version_item(it):
    ap = it.get('apercu') if isinstance(it.get('apercu'), dict) else {}
    return str(it.get('version') or ap.get('version') or '')


def empreinte(famille, ref, question, choix, autre='', version=''):
    brut = json.dumps([famille, ref, ' '.join(str(question).split()), choix, ' '.join(str(autre or '').split()), version],
                      ensure_ascii=False)
    return hashlib.sha256(brut.encode('utf-8')).hexdigest()[:16]


def _seq(base, reg):
    """Nombre de révocations déjà enregistrées pour cette base : une décision révoquée puis re-validée repart avec un nouveau n°."""
    return sum(1 for r in reg if r['base'] == base and r.get('etat') == 'revoque')


def _cle_kanban(base, reg):
    return 'atoi-%s-%d' % (base, _seq(base, reg))


# -- carte Kanban (effet externe, remplaçable en test) ---------------------------------------------------------
def _env():
    return {k: v for k, v in os.environ.items() if not k.startswith('HERMES_KANBAN') and k != 'HERMES_DELEGATED_CHILD_CONTEXT'}


def _kanban(*args, entree=None, timeout=40):
    r = subprocess.run([config.HERMES_CLI, '-p', config.PROFILE_NAME, 'kanban'] + list(args), input=entree,
                       capture_output=True, text=True, timeout=timeout, env=_env())
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout or 'Kanban refusé')[-240:])
    return r.stdout


def carte_args(titre, cle, assignee, tenant, priorite, parent=None):
    """Arguments CLI d'une carte de mission (hors board) : exécutant DeepSeek épinglé."""
    args = ['create', '--idempotency-key', cle, '--created-by', 'mission-control', '--tenant', tenant,
            '--priority', str(priorite), '--body-file', '-', '--json']
    if assignee:
        args += ['--assignee', assignee]
        if assignee == ASSIGNEE:
            args += ['--model', WORKER_MODEL, '--provider', WORKER_PROVIDER]
    if parent and CARD_RE.fullmatch(parent):
        args += ['--parent', parent]
    args.append(titre)
    return args


def creer_carte(board, titre, corps, cle, assignee=ASSIGNEE, tenant=TENANT, priorite=5, parent=None):
    """Crée (ou retrouve, par clé d'idempotence) la carte de mission. Renvoie l'identifiant `t_…`."""
    if factice():
        cid = 't_' + hashlib.sha1(cle.encode()).hexdigest()[:8]
        with (_dir() / 'cartes-factices.jsonl').open('a', encoding='utf-8') as f:
            f.write(json.dumps({'ts': maintenant(), 'id': cid, 'cle': cle, 'board': board, 'titre': titre, 'assignee': assignee,
                                'corps': corps}, ensure_ascii=False) + '\n')
        return cid
    args = ['--board', board] + carte_args(titre, cle, assignee, tenant, priorite, parent)
    out = _kanban(*args, entree=corps)
    try:
        d = json.loads(out)
        cid = d.get('id') or (d.get('task') or {}).get('id')
    except ValueError:
        cid = None
    if not cid:
        m = CARD_RE.search(out or '')
        cid = m.group(0) if m else None
    if not cid:
        raise RuntimeError('Carte créée mais identifiant illisible')
    return cid


def _db(board):
    if board == 'default':
        return config.KANBAN_DB
    return config.KANBAN_DB.parent / 'kanban' / 'boards' / board / 'kanban.db'


def statut_carte(board, card):
    if factice():
        return 'ready'
    try:
        c = sqlite3.connect(Path(_db(board)).resolve().as_uri() + '?mode=ro', uri=True, timeout=5)
        try:
            r = c.execute('select status from tasks where id=?', (card,)).fetchone()
        finally:
            c.close()
        return r[0] if r else None
    except (sqlite3.Error, OSError):
        return None


def commenter(board, card, texte):
    if factice():
        with (_dir() / 'cartes-factices.jsonl').open('a', encoding='utf-8') as f:
            f.write(json.dumps({'ts': maintenant(), 'id': card, 'commentaire': texte}, ensure_ascii=False) + '\n')
        return
    _kanban('--board', board, 'comment', card, '--author', 'mission-control', '--', texte)


def archiver(board, card):
    if factice():
        with (_dir() / 'cartes-factices.jsonl').open('a', encoding='utf-8') as f:
            f.write(json.dumps({'ts': maintenant(), 'id': card, 'archive': True}, ensure_ascii=False) + '\n')
        return
    _kanban('--board', board, 'archive', card)


# -- spécification du lancement ---------------------------------------------------------------------------------
def spec_qcm(s, it, choix, carte_attend=False):
    """Que doit faire ce choix ? Renvoie {mode, ...} avec mode ∈ mission | direct | carte | aucun | donnee.

    1. déclaration explicite de l'item (`declenchement[choix]` ou `[*]`) ou du lot ;
    2. sinon : refus/report = aucun ; lot avec hook = action directe du lot ; carte qui attend = reprise ; oui = mission
       générique ; correction = mission « corriger seulement » ; autre choix (valeur) = donnée consommée par le lot."""
    for src in (it.get('declenchement'), s.get('declenchement')):
        if isinstance(src, dict):
            d = src.get(choix) or src.get('*')
            if isinstance(d, dict) and d.get('mode') in ('mission', 'direct', 'aucun', 'donnee'):
                return dict(d)
    if choix in NEGATIFS:
        return {'mode': 'aucun'}
    hook = s.get('hook')
    if isinstance(hook, list) and hook:
        return {'mode': 'direct'}
    if carte_attend:
        return {'mode': 'carte'}
    if choix in POSITIFS:
        return {'mode': 'mission', 'generique': True}
    if choix in CORRECTIONS:
        return {'mode': 'mission', 'generique': True, 'correction': True}
    return {'mode': 'donnee'}


def _garde_cmd(cle_base):
    return '/usr/bin/python3 %s verifier %s' % (SCRIPT, cle_base)


def corps_mission(spec, ctx, base, cle):
    """Corps de la carte : portée exacte, garde avant effet, interdits. Écrit pour un worker qui ne voit pas la conversation."""
    corr = bool(spec.get('correction') or ctx.get('choix') in CORRECTIONS and not spec.get('objectif'))
    objectif = spec.get('objectif') or (
        'CORRECTION SEULEMENT : applique la précision de Thibaud à CE livrable, produis une nouvelle version, re-soumets-la dans '
        '« À toi » (aucun lancement, aucune publication, aucun envoi).' if corr else
        'Exécute exactement l\'action décrite par la question validée, rien de plus.')
    atoi_py = str(Path(__file__).with_name('atoi.py'))
    lignes = [
        '# Mission bornée — décision validée dans « À toi »',
        '',
        '**Validée par Thibaud** : %s' % ctx.get('libelle_choix', ctx.get('choix', '')),
        '**Question** : %s' % ctx.get('question', ''),
    ]
    if ctx.get('autre'):
        lignes.append('**Précision de Thibaud** : %s' % ctx['autre'])
    if ctx.get('aide'):
        lignes.append('**Contexte de la question** :\n%s' % str(ctx['aide'])[:1800])
    lignes += [
        '',
        '## Portée (rien d\'autre)',
        objectif,
    ]
    if spec.get('livrable'):
        lignes.append('**Livrable attendu** : %s' % spec['livrable'])
    if spec.get('limites'):
        lignes.append('**Limites** : %s' % spec['limites'])
    lignes += [
        '',
        '## Garde — OBLIGATOIRE juste avant tout effet externe (publication, envoi, écriture hors de ton espace)',
        'Lance : `%s`' % _garde_cmd(base),
    ]
    for g in spec.get('garde') or []:
        if isinstance(g, list) and all(isinstance(x, str) for x in g):
            lignes.append('Puis : `%s`' % ' '.join(g))
    lignes += [
        'Si une garde sort en erreur (code ≠ 0) : la décision a changé (refus, report, révocation, nouvelle version) ou n\'est plus '
        'valable. **N\'exécute rien**, commente la carte avec la raison puis clôture-la `kanban_complete` en écrivant « annulée : '
        'décision plus valable ».',
        '',
        '## Règles',
        '- Une seule exécution : la clé de cette carte est `%s`. Si le livrable existe déjà (relis la cible), ne le refais pas.' % cle,
        '- Ne fais aucun autre effet que celui nommé ci-dessus. Pas d\'envoi, de paiement, de publication ou de signature hors de la portée.',
        '- Blocage (accès, compte) : `kanban_block(kind=capability)` avec la raison ; ne rejoue pas à l\'aveugle.',
        '- RÈGLE À TOI (24/12/2026) : aucune question à Thibaud dans la carte, le commentaire ou le compte rendu. S\'il faut une '
        'décision de Thibaud, crée-la dans « À toi » avant de bloquer : `python3 ' + atoi_py + ' demander --carte <id> --board gona '
        '--question "… ?" --contexte "…" --reco oui|non --choix-oui "…" --choix-non "…"`, puis bloque avec le motif neutre '
        '`En attente de ta réponse dans À toi (lot <lot>)`. Jamais de décision pour un budget de tour ou un blocage technique '
        'récupérable ; jamais lever un verrou de sécurité ni relancer une carte arrêtée par Thibaud ; ne jamais approuver à sa place.',
        '- Clôture : `kanban_complete(result=…)` avec le rapport complet (ce qui est fait, preuve relue sur la cible, limites). '
        'Aucune question dans le résultat : au plus « Une question t\'attend dans À toi ».',
        '',
        '_Source : Mission Control · lot `%s` · question `%s` · empreinte `%s`._' % (ctx.get('ref', ''), ctx.get('item', ''), base),
    ]
    if ctx.get('card'):
        lignes.append('_Carte d\'origine : `%s`._' % ctx['card'])
    return '\n'.join(lignes)


def _titre(spec, ctx):
    if spec.get('titre'):
        return str(spec['titre'])[:160]
    q = ' '.join(str(ctx.get('question', '')).split())
    pref = 'À toi — corriger' if (spec.get('correction') or ctx.get('choix') in CORRECTIONS) else 'À toi — lancer'
    return ('%s : %s' % (pref, q))[:160]


# -- cœur ---------------------------------------------------------------------------------------------------------
def _revoquer_precedents(famille, ref, item, base_courante, motif, board):
    """Une nouvelle réponse sur la même question révoque les lancements précédents d'un autre choix ou d'une autre version."""
    reg = _lire_registre()
    for base, ev in dernier_par_base(reg).items():
        if base == base_courante or ev.get('famille') != famille or ev.get('ref') != ref or ev.get('item') != item:
            continue
        if ev.get('etat') not in ACTIFS:
            continue
        card = ev.get('card')
        msg = 'révoquée : %s' % motif
        if card and CARD_RE.fullmatch(card):
            st = statut_carte(ev.get('board') or board, card)
            try:
                if st in ('ready', 'todo', 'triage', 'blocked', 'scheduled'):
                    commenter(ev.get('board') or board, card, 'DÉCISION RÉVOQUÉE par Thibaud (%s). Mission non démarrée : archivée.' % motif)
                    archiver(ev.get('board') or board, card)
                    msg += ' ; carte non démarrée archivée'
                elif st == 'running':
                    commenter(ev.get('board') or board, card, 'DÉCISION RÉVOQUÉE par Thibaud (%s). Arrête-toi : la garde `verifier` échoue désormais.' % motif)
                    msg += ' ; carte en cours prévenue (la garde l\'arrête)'
                elif st == 'done':
                    commenter(ev.get('board') or board, card, 'Décision révoquée après exécution (%s) : rien n\'est défait automatiquement.' % motif)
                    msg += ' ; carte déjà terminée, rien défait'
            except Exception as e:   # noqa: BLE001 — la révocation est tracée même si le commentaire échoue
                msg += ' ; carte non prévenue (%s)' % str(e)[:80]
        _noter(base=base, famille=famille, ref=ref, item=item, etat='revoque', card=card, board=ev.get('board'), msg=msg)


def _lancer(base, spec, ctx, board, reg_state=None):
    """Crée la carte (sous verrou, déjà vérifié par l'appelant). Renvoie l'événement enregistré."""
    reg = _lire_registre()
    cle = _cle_kanban(base, reg)
    corps = corps_mission(spec, ctx, base, cle)
    titre = _titre(spec, ctx)
    essais = 1 + sum(1 for r in reg if r['base'] == base and r.get('etat') == 'echec' and r.get('cle') == cle)
    try:
        cid = creer_carte(board, titre, corps, cle, assignee=spec.get('assignee', ASSIGNEE), tenant=spec.get('tenant', TENANT),
                          priorite=int(spec.get('priorite', 5)), parent=None)
    except Exception as e:   # noqa: BLE001
        return _noter(base=base, famille=ctx['famille'], ref=ctx.get('ref'), item=ctx.get('item'), choix=ctx.get('choix'),
                      etat='echec', cle=cle, board=board, essais=essais, msg='Carte non créée : %s' % str(e)[:160],
                      set=ctx.get('ref'), question=ctx.get('question', '')[:200])
    return _noter(base=base, famille=ctx['famille'], ref=ctx.get('ref'), item=ctx.get('item'), choix=ctx.get('choix'),
                  etat='lance', card=cid, cle=cle, board=board, msg='Mission lancée : %s' % titre[:100], titre=titre[:160],
                  question=ctx.get('question', '')[:200], autre=ctx.get('autre', ''), version=ctx.get('version', ''))


def _verifier_reponse_courante(famille, ref, item, choix, autre):
    """Dernière décision avant effet : la dernière réponse du lot pour cette question doit être celle qu'on lance."""
    if famille != 'qcm':
        return True, ''
    import qcm
    last = qcm._answers().get((ref, item))
    if not last:
        return False, 'aucune réponse enregistrée'
    if last.get('source') != 'mission-control':
        return False, 'réponse non issue de Mission Control'
    if last.get('choice') != choix or (last.get('other') or '') != (autre or ''):
        return False, 'une réponse plus récente a remplacé celle-ci (%s)' % last.get('choice')
    return True, ''


def declencher(famille, ref, item, choix, autre, spec, ctx, board=BOARD_DEFAUT, version=''):
    """Point d'entrée commun. Idempotent. Renvoie {etat, msg, card}."""
    with verrou():
        actif_depuis()
        reg = _lire_registre()
        question = ctx.get('question', '')
        emp = empreinte(famille, ref, question, choix, autre, version)
        base = hashlib.sha1(('%s|%s|%s|%s' % (famille, ref, item, emp)).encode()).hexdigest()[:16]
        ctx = dict(ctx, famille=famille, ref=ref, item=item, choix=choix, autre=autre or '', version=version)
        mode = spec.get('mode', 'aucun')
        _revoquer_precedents(famille, ref, item, base, 'nouveau choix : %s' % choix, board)
        prev = dernier_par_base().get(base)
        if prev and prev.get('etat') in ACTIFS + ('direct', 'carte', 'aucun', 'donnee'):
            return {'etat': 'deja', 'msg': 'Déjà pris en compte (%s) : rien n\'est relancé.' % prev.get('msg', prev.get('etat')),
                    'card': prev.get('card'), 'base': base}
        if mode in ('aucun', 'donnee', 'direct', 'carte'):
            msg = {'aucun': 'Rien ne démarre pour ce choix (refus, report ou sans suite).',
                   'donnee': 'Réponse enregistrée : donnée consommée par le lot.',
                   'direct': 'Action directe du lot lancée (hook) ; aucune seconde carte.',
                   'carte': 'La carte liée repart quand le lot est complet.'}[mode]
            ev = _noter(base=base, famille=famille, ref=ref, item=item, choix=choix, etat=mode, msg=msg, question=question[:200])
            return {'etat': mode, 'msg': msg, 'card': None, 'base': base}
        ok, why = _verifier_reponse_courante(famille, ref, item, choix, autre)
        if not ok:
            ev = _noter(base=base, famille=famille, ref=ref, item=item, choix=choix, etat='revoque', msg='Non lancé : %s' % why)
            return {'etat': 'revoque', 'msg': 'Non lancé : %s' % why, 'card': None, 'base': base}
        ev = _lancer(base, spec, ctx, board)
        return {'etat': ev['etat'], 'msg': ev['msg'], 'card': ev.get('card'), 'base': base}


# -- QCM ---------------------------------------------------------------------------------------------------------
def _ctx_qcm(s, it, ch, autre):
    return {'question': it.get('question', ''), 'aide': it.get('aide', ''), 'libelle_choix': ch.get('label', ch['id']),
            'card': s.get('card'), 'ref': s['id']}


def apres_reponse_qcm(s, it, ch, autre, proc=None, carte_attend=False):
    """Appelé par qcm.answer, sous le verrou du lot, après l'enregistrement de la réponse et le lancement du hook.

    Mission déclarée + hook : la carte part APRÈS la fin du hook (les pièces et le registre d'approbation sont à jour)."""
    spec = spec_qcm(s, it, ch['id'], carte_attend)
    ctx = _ctx_qcm(s, it, ch, autre)
    board = s.get('board') or BOARD_DEFAUT
    version = version_item(it)
    if spec['mode'] == 'mission' and proc is not None:
        reg = _lire_registre()
        emp = empreinte('qcm', s['id'], it.get('question', ''), ch['id'], autre, version)
        base = hashlib.sha1(('qcm|%s|%s|%s' % (s['id'], it['id'], emp)).encode()).hexdigest()[:16]
        prev = dernier_par_base(reg).get(base)
        if prev and prev.get('etat') in ACTIFS:
            return {'etat': 'deja', 'msg': 'Déjà lancé : rien n\'est relancé.', 'card': prev.get('card'), 'base': base}
        _revoquer_precedents('qcm', s['id'], it['id'], base, 'nouveau choix : %s' % ch['id'], board)
        _noter(base=base, famille='qcm', ref=s['id'], item=it['id'], choix=ch['id'], etat='planifie', set=s['id'],
               msg='Mise à jour du lot, puis lancement de la mission.', question=it.get('question', '')[:200],
               autre=autre or '', version=version)
        threading.Thread(target=_apres_hook, args=(s['id'], it['id'], ch['id'], autre, proc), daemon=True,
                         name='declencheur-' + base).start()
        return {'etat': 'planifie', 'msg': 'Mise à jour du lot, puis lancement de la mission.', 'card': None, 'base': base}
    return declencher('qcm', s['id'], it['id'], ch['id'], autre, spec, ctx, board, version)


def _apres_hook(set_id, item_id, choix, autre, proc):
    try:
        try:
            rc = proc.wait(timeout=HOOK_WAIT_S) if proc is not None else 0
        except subprocess.TimeoutExpired:
            rc = None
        _terminer_planifie(set_id, item_id, choix, autre, rc)
    except Exception as e:   # noqa: BLE001 — fil de fond : l'état doit rester lisible
        try:
            _noter(base='x-' + set_id, famille='qcm', ref=set_id, item=item_id, etat='echec', msg='Lancement interrompu : %s' % str(e)[:140])
        except OSError:
            pass


def _terminer_planifie(set_id, item_id, choix, autre, rc):
    import qcm
    with qcm._verrou(), verrou():
        _terminer_verrouille(set_id, item_id, choix, autre, rc)


def _terminer_verrouille(set_id, item_id, choix, autre, rc):
    """Appelé sous qcm._verrou() puis verrou()."""
    import qcm
    if True:
        s = next((x for x in qcm._sets() if x['id'] == set_id), None)
        it = next((i for i in (s or {}).get('items', []) if isinstance(i, dict) and i.get('id') == item_id), None)
        ch = next((c for c in (it or {}).get('choices', []) if c.get('id') == choix), None)
        if not (s and it and ch):
            return
        emp = empreinte('qcm', set_id, it.get('question', ''), choix, autre, version_item(it))
        base = hashlib.sha1(('qcm|%s|%s|%s' % (set_id, item_id, emp)).encode()).hexdigest()[:16]
        if rc != 0:
            _noter(base=base, famille='qcm', ref=set_id, item=item_id, choix=choix, etat='echec', set=set_id,
                   essais=MAX_ESSAIS, msg='Mise à jour du lot %s : mission non lancée.' % ('trop longue' if rc is None else 'en échec (code %s)' % rc),
                   question=it.get('question', '')[:200])
            return
        # le planifié devient un lancement : on retire l'état « planifie » en le remplaçant par le résultat
        _marquer_fin_planifie(base)
        spec = spec_qcm(s, it, choix)
        declencher('qcm', set_id, item_id, choix, autre, spec, _ctx_qcm(s, it, ch, autre), s.get('board') or BOARD_DEFAUT, version_item(it))


def _marquer_fin_planifie(base):
    """Le « planifie » est remplacé par « attente_lancement » pour que `declencher` ne le prenne pas pour un doublon."""
    prev = dernier_par_base().get(base)
    if prev and prev.get('etat') == 'planifie':
        _noter(base=base, famille=prev.get('famille'), ref=prev.get('ref'), item=prev.get('item'), choix=prev.get('choix'),
               etat='attente_lancement', msg='Lot à jour, lancement en cours.')


# -- ask.py : proposition acceptée ------------------------------------------------------------------------------
def proposition_acceptee(rec, board=BOARD_DEFAUT, dossier=None):
    """Une proposition acceptée (ask.py) crée déjà une action dans la file de la boucle ; ici : la mission démarre tout de suite
    et l'action est mise « bloquée » (prérequis = la carte) pour qu'aucun cycle ne la lance une seconde fois."""
    if not isinstance(rec, dict) or rec.get('action') != 'accept' or not rec.get('file'):
        return {'etat': 'aucun', 'msg': 'Pas une acceptation.'}
    fichier = str(rec['file'])
    aid, mission = rec.get('action_id'), rec.get('action_created_in')
    texte = ''
    try:
        texte = (Path(dossier or PROFILE / 'refonte/propositions') / Path(fichier).name).read_text(encoding='utf-8')[:3500]
    except OSError:
        pass
    m = re.search(r'^# (.+)$', texte, re.M)
    titre = m.group(1).strip() if m else fichier
    ctx = {'question': 'Proposition acceptée : %s' % titre, 'aide': texte, 'libelle_choix': 'Accepter', 'ref': fichier,
           'item': fichier, 'choix': 'accept', 'autre': ''}
    spec = {'mode': 'mission', 'titre': 'Proposition acceptée — %s' % titre[:110],
            'objectif': 'Mets en œuvre la proposition acceptée%s. Une acceptation n\'autorise PAS un effet externe : prépare brouillons, '
                        'fichiers et code ; tout envoi, paiement, signature ou publication reste une question « À toi » distincte.'
                        % (' (action %s de %s)' % (aid, mission) if aid else ''),
            'livrable': 'Livrable concret relu sur sa cible ; action %s marquée faite.' % aid if aid else 'Livrable concret relu sur sa cible.'}
    with verrou():
        res = declencher('ask', 'propositions', fichier, 'accept', '', spec, ctx, board, '')
        if res.get('etat') == 'lance' and aid and mission and not factice():
            try:
                subprocess.run(['/usr/bin/python3', str(PROFILE / 'scripts/actions.py'), 'block', aid, mission,
                                'lancée par la carte %s (À toi : proposition acceptée)' % res['card']],
                               capture_output=True, text=True, timeout=30, check=True)
            except Exception as e:   # noqa: BLE001 — pire cas : la boucle voit l'action ; la carte reste unique par clé
                res['msg'] += ' (action non verrouillée côté boucle : %s)' % str(e)[:80]
        return res


# -- comptes rendus ---------------------------------------------------------------------------------------------
def decision_compte_rendu(task, board, question, choix, texte, cle):
    """Décision d'un compte rendu : oui ou réponse libre = mission de suite ; non = rien (le commentaire est déjà posé)."""
    if choix == 'non':
        return declencher('report', task, cle, 'non', '', {'mode': 'aucun'}, {'question': question}, board or BOARD_DEFAUT)
    spec = {'mode': 'mission', 'objectif': 'Réalise la suite que cette décision valide, rien de plus : %s'
                                           % ('oui à la question ci-dessus.' if choix == 'oui' else 'réponse de Thibaud : %s' % texte[:300]),
            'titre': 'Décision du compte rendu — %s' % ' '.join(question.split())[:100]}
    ctx = {'question': question, 'libelle_choix': 'Oui' if choix == 'oui' else 'Réponse libre', 'ref': task, 'item': cle,
           'card': task}
    return declencher('report', task, cle, choix, texte, spec, ctx, board or BOARD_DEFAUT, '')


# -- gate (cartes en attente) ----------------------------------------------------------------------------------
def noter_gate(card, question, reponse, effet, dossier=None):
    """La carte repart ou se clôt par gate.py : aucune seconde carte, seulement la trace visible.
    `dossier` : registre voisin du journal de décisions utilisé (tests isolés = registre isolé)."""
    _forcer['dir'] = dossier
    try:
        _noter_gate(card, question, reponse, effet)
    finally:
        _forcer['dir'] = None


def _noter_gate(card, question, reponse, effet):
    with verrou():
        emp = empreinte('gate', card, question, reponse)
        base = hashlib.sha1(('gate|%s|%s|%s' % (card, card, emp)).encode()).hexdigest()[:16]
        if dernier_par_base().get(base):
            return
        _noter(base=base, famille='gate', ref=card, item=card, choix=reponse, etat='direct', card=card,
               msg=('Carte %s relancée' % card) if effet != 'close' else 'Carte %s clôturée' % card, question=question[:200])


# -- vue, garde, balayage ---------------------------------------------------------------------------------------
def vue(ref=None, limite=8):
    """Suivi visible : derniers lancements (état réel de la carte relu en lecture seule)."""
    out = []
    for ev in reversed(list(dernier_par_base().values())):
        if ev.get('etat') in ('revoque',) and not ev.get('card'):
            continue
        if ref and ev.get('ref') != ref:
            continue
        if ev.get('etat') in ('aucun', 'donnee'):
            continue
        d = {k: ev.get(k) for k in ('ts', 'famille', 'ref', 'item', 'choix', 'etat', 'card', 'msg', 'titre', 'question', 'base')}
        if ev.get('card') and ev.get('etat') == 'lance':
            d['statut'] = statut_carte(ev.get('board') or BOARD_DEFAUT, ev['card'])
        out.append(d)
    return sorted(out, key=lambda d: d.get('ts') or '', reverse=True)[:limite]


def garde(base):
    """Dernière décision avant effet : (ok, raison). La base doit être le dernier événement actif de sa question."""
    reg = _lire_registre()
    ev = dernier_par_base(reg).get(base)
    if not ev:
        return False, 'décision inconnue'
    if ev.get('etat') in ('revoque', 'echec'):
        return False, 'décision %s : %s' % (ev['etat'], ev.get('msg', ''))
    if ev.get('etat') not in ('lance', 'planifie', 'attente_lancement'):
        return False, 'aucun lancement valide (%s)' % ev.get('etat')
    # une réponse plus récente sur la même question (autre choix ou version) invalide celle-ci
    for b, e in dernier_par_base(reg).items():
        if b != base and e.get('famille') == ev.get('famille') and e.get('ref') == ev.get('ref') and e.get('item') == ev.get('item') \
                and e.get('ts', '') > ev.get('ts', '') and e.get('etat') not in ('revoque',):
            return False, 'réponse plus récente (%s)' % e.get('choix')
    if ev.get('famille') == 'qcm':
        import qcm
        last = qcm._answers().get((ev['ref'], ev['item']))
        if not last:
            return False, 'réponse introuvable'
        if last.get('source') != 'mission-control':
            return False, 'réponse non issue de Mission Control'
        if last.get('choice') != ev.get('choix') or (last.get('other') or '') != (ev.get('autre') or ''):
            return False, 'la réponse a changé depuis la validation (%s)' % last.get('choice')
        s = next((x for x in qcm._sets() if x['id'] == ev['ref']), None)
        it = next((i for i in (s or {}).get('items', []) if isinstance(i, dict) and i.get('id') == ev['item']), None)
        if it is not None and version_item(it) != (ev.get('version') or ''):
            return False, 'la version a changé depuis la validation'
    return True, 'décision toujours valable'


def balayer(maintenant_ts=None):
    """Reprise sûre : relance les lancements interrompus ou en échec (3 essais), traite les réponses enregistrées sans suite.
    Ne rejoue jamais une réponse antérieure à `actif-depuis`. Renvoie la liste des événements produits."""
    import qcm
    faits = []
    t = maintenant_ts or time.time()
    depuis = actif_depuis()
    with qcm._verrou(), verrou():
        reg = _lire_registre()
        etats = dernier_par_base(reg)
        for base, ev in etats.items():
            age = t - time.mktime(time.strptime(ev['ts'], '%Y-%m-%dT%H:%M:%S'))
            if ev.get('famille') != 'qcm':
                continue
            if ev.get('etat') in ('planifie', 'attente_lancement') and age > HOOK_WAIT_S + 60:
                try:
                    _terminer_verrouille(ev['ref'], ev['item'], ev['choix'], _autre_de(ev), 0)
                    faits.append((base, 'repris'))
                except Exception as e:   # noqa: BLE001
                    faits.append((base, 'echec %s' % e))
            elif ev.get('etat') == 'echec' and ev.get('essais', 1) < MAX_ESSAIS and age > 120 and ev.get('choix'):
                try:
                    _retenter(ev)
                    faits.append((base, 'retente'))
                except Exception as e:   # noqa: BLE001
                    faits.append((base, 'echec %s' % e))
        # réponses sans suite
        connus = {(e.get('ref'), e.get('item'), e.get('choix')) for e in dernier_par_base().values() if e.get('famille') == 'qcm'}
        for (sid, iid), r in qcm._answers().items():
            if r.get('source') != 'mission-control' or str(r.get('ts', '')) < depuis or (sid, iid, r.get('choice')) in connus:
                continue
            s = next((x for x in qcm._sets() if x['id'] == sid), None)
            it = next((i for i in (s or {}).get('items', []) if isinstance(i, dict) and i.get('id') == iid), None)
            ch = next((c for c in (it or {}).get('choices', []) if c.get('id') == r.get('choice')), None)
            if s and it and ch:
                res = apres_reponse_qcm(s, it, ch, r.get('other') or '', None, False)
                faits.append((sid + '/' + iid, res.get('etat')))
    return faits


def _autre_de(ev):
    import qcm
    last = qcm._answers().get((ev['ref'], ev['item']))
    return (last or {}).get('other') or ''


def _retenter(ev):
    import qcm
    s = next((x for x in qcm._sets() if x['id'] == ev['ref']), None)
    it = next((i for i in (s or {}).get('items', []) if isinstance(i, dict) and i.get('id') == ev['item']), None)
    ch = next((c for c in (it or {}).get('choices', []) if c.get('id') == ev['choix']), None)
    if not (s and it and ch):
        return
    autre = _autre_de(ev)
    spec = spec_qcm(s, it, ch['id'])
    if spec.get('mode') != 'mission':
        return
    ok, why = _verifier_reponse_courante('qcm', ev['ref'], ev['item'], ch['id'], autre)
    if not ok:
        return
    emp = empreinte('qcm', ev['ref'], it.get('question', ''), ch['id'], autre, version_item(it))
    base = hashlib.sha1(('qcm|%s|%s|%s' % (ev['ref'], ev['item'], emp)).encode()).hexdigest()[:16]
    ctx = dict(_ctx_qcm(s, it, ch, autre), famille='qcm', item=ev['item'], choix=ch['id'], autre=autre, version=version_item(it))
    _lancer(base, spec, ctx, s.get('board') or BOARD_DEFAUT)


def relancer_lot(set_id):
    """Bouton « Relancer » : rejoue les lancements en échec du lot, sans doublon."""
    import qcm
    res = []
    with qcm._verrou(), verrou():
        for base, ev in dernier_par_base().items():
            if ev.get('ref') == set_id and ev.get('famille') == 'qcm' and ev.get('etat') in ('echec', 'planifie', 'attente_lancement'):
                _retenter(ev) if ev.get('etat') == 'echec' else _terminer_verrouille(ev['ref'], ev['item'], ev['choix'], _autre_de(ev), 0)
                res.append(base)
    return res


_boucle = {'on': False}


def demarrer(intervalle=180):
    """Fil de reprise du serveur (une fois) : balayage au démarrage puis toutes les `intervalle` secondes."""
    if _boucle['on']:
        return
    _boucle['on'] = True

    def run():
        while True:
            try:
                balayer()
            except Exception:   # noqa: BLE001 — ne jamais arrêter le serveur
                pass
            time.sleep(intervalle)
    threading.Thread(target=run, daemon=True, name='declencheur-balayage').start()


def _main(argv):
    if len(argv) >= 3 and argv[1] == 'verifier':
        ok, why = garde(argv[2])
        print(json.dumps({'ok': ok, 'raison': why}, ensure_ascii=False))
        return 0 if ok else 3
    if len(argv) >= 2 and argv[1] == 'balayer':
        print(json.dumps(balayer(), ensure_ascii=False))
        return 0
    if len(argv) >= 2 and argv[1] == 'vue':
        print(json.dumps(vue(), ensure_ascii=False, indent=1))
        return 0
    print('usage : declencheur.py verifier CLÉ | balayer | vue')
    return 2


if __name__ == '__main__':
    sys.exit(_main(sys.argv))
