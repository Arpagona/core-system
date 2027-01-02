"""Devis chiffré avec choix du prix dans « À toi », puis brouillon Compta + PDF + brouillon de mail.

Parcours (module Compta existant : devis-vocal / devis-corriger ; aucune validation, aucun envoi) :

  1. `proposer`  : calcule une FOURCHETTE à partir des tarifs réels (`devis_tarifs.json`) et d'hypothèses signalées,
                   résout le client sans créer de doublon, puis pose un lot « À toi » (prix recommandé, alternatives,
                   montant libre ; HT/TTC explicites). Rien n'est créé dans Compta à ce stade.
  2. choix       : Thibaud clique. Le hook du lot (`appliquer`) crée ou corrige le brouillon de devis (devis-vocal /
                   devis-corriger), génère le PDF d'aperçu (filigrane BROUILLON tant que le devis n'est pas envoyé),
                   dépose un brouillon de mail dans la bonne boîte avec ce PDF, contrôle MIME et montants.
  3. suite       : second lot « À toi » (j'envoie moi-même / changer le prix / pas maintenant).
  4. `actualiser`: après la validation humaine dans Compta, regénère PDF et brouillon (même prix, même document).

Garde-fous : le module n'appelle jamais devis_valider, emettre, envoye, devis_statut ; il n'envoie aucun mail ; l'entité
fixe la boîte (lab3d → contact@lab3d.fr) ; un client absent n'est créé que sur la demande explicite du lot ; un état
par dossier (`<QCM_DIR>/devis/<lot>/etat.json`, verrou fcntl) rend chaque étape idempotente. Bibliothèque standard + pdftotext (facultatif).
"""
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import formatdate, make_msgid
from pathlib import Path

HERE = Path(__file__).resolve().parent
TARIFS_DEFAUT = HERE / 'devis_tarifs.json'
MAIL_HUB = Path(os.environ.get('GONA_MAIL_HUB', str(Path.home() / '.hermes/profiles/gpt5/scripts/mail_hub.py')))
ENTITE_BOITE = {'lab3d': 'lab3d', 'arpagona': 'arpagona'}     # une entité écrit depuis SA boîte, jamais l'autre
INTERDITS = ('devis_valider', 'emettre', 'envoye', 'devis_statut', 'paiement', 'avoir', 'profil_confirmer')
ID_LOT = re.compile(r'[a-z0-9][a-z0-9_.-]{0,63}')
MONTANT_MAX = Decimal('100000')


class DevisPrixError(Exception):
    pass


# ------------------------------------------------------------------------------------------------ outils
def D(x, default='0'):
    try:
        return Decimal(str(x).replace(',', '.').replace('\u202f', '').replace('\xa0', '').replace(' ', ''))
    except Exception:
        return Decimal(default)


def nb(x):
    """Nombre sans exposant, virgule française : Decimal('1.15E+3') → « 1 150 »."""
    s = format(Decimal(x).normalize(), 'f')
    ent, _, dec = s.partition('.')
    ent = '{:,}'.format(int(ent)).replace(',', '\u00a0')
    return ent + (',' + dec if dec else '')


def arrondi_haut(x, pas):
    pas = Decimal(str(pas))
    return (x / pas).to_integral_value(rounding=ROUND_CEILING) * pas


def arrondi(x, pas):
    pas = Decimal(str(pas))
    return (x / pas).to_integral_value(rounding=ROUND_HALF_UP) * pas


def eur(x, decimales=None):
    """1100 → « 1 100 € » ; 12,5 → « 12,50 € »."""
    x = Decimal(x)
    if decimales is None:
        decimales = 0 if x == x.to_integral_value() else 2
    s = '{:,.{n}f}'.format(x, n=decimales).replace(',', '\u00a0').replace('.', ',')
    return s + '\u00a0€'


def slug(s, n=40):
    s = unicodedata.normalize('NFKD', str(s)).encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')[:n] or 'x'


def _qcm():
    import qcm
    return qcm


def dossier(lot):
    if not ID_LOT.fullmatch(str(lot)):
        raise DevisPrixError('Identifiant de lot invalide')
    d = _qcm().QCM_DIR / 'devis' / lot
    d.mkdir(parents=True, exist_ok=True)
    return d


def tarifs(entity):
    base = json.loads(TARIFS_DEFAUT.read_text(encoding='utf-8'))
    prive = Path(os.environ.get('GONA_DEVIS_TARIFS', ''))
    if prive.is_file():
        for k, v in json.loads(prive.read_text(encoding='utf-8')).items():
            if isinstance(v, dict) and isinstance(base.get(k), dict):
                base[k].update(v)
            else:
                base[k] = v
    t = base.get(entity)
    if not isinstance(t, dict):
        raise DevisPrixError("Aucun tarif vérifié pour l'entité « %s » : donne une fourchette explicite (--fourchette bas:reco:haut)." % entity)
    return t


# ------------------------------------------------------------------------------------------------ estimation
def _borne(v, nom):
    """Nombre ou [bas, haut] → (bas, haut) Decimal."""
    if v is None:
        return None
    if isinstance(v, (list, tuple)):
        if len(v) != 2:
            raise DevisPrixError('%s : [bas, haut] attendu' % nom)
        lo, hi = D(v[0]), D(v[1])
    else:
        lo = hi = D(v)
    if lo < 0 or hi < lo:
        raise DevisPrixError('%s : bornes incohérentes' % nom)
    return lo, hi


def estimer(spec, t, regime='franchise'):
    """Fourchette de prix. `spec` : hauteur_mm | matiere_g + machine_h, prepa_h, finition_h, modele_h, licence_eur (tous [bas, haut] ou nombre).
    Une valeur absente de `spec` et des tarifs n'est jamais inventée : elle reste « non chiffrée »."""
    spec = spec or {}
    hyp, cond, non_chiffre = [], [], []
    ref = t.get('reference_cmykw') or {}
    matiere = _borne(spec.get('matiere_g'), 'matiere_g')
    machine = _borne(spec.get('machine_h'), 'machine_h')
    haut_mm = D(spec['hauteur_mm']) if spec.get('hauteur_mm') else None
    if (matiere is None or machine is None):
        if not (haut_mm and ref):
            raise DevisPrixError('Il faut la masse et la durée de tranchage, ou une hauteur pour mettre à l\'échelle la référence mesurée.')
        k = float(haut_mm / D(ref['hauteur_mm']))
        e_lo, e_hi = ref['exposants']
        mg = (D(ref['masse_g']) * D(k ** e_lo), D(ref['masse_g']) * D(k ** e_hi))
        mh = (D(ref['duree_h']) * D(k ** e_lo), D(ref['duree_h']) * D(k ** e_hi))
        matiere = matiere or (mg[0].quantize(Decimal('1')), mg[1].quantize(Decimal('1')))
        machine = machine or (mh[0].quantize(Decimal('1')), mh[1].quantize(Decimal('1')))
        hyp.append('Masse et durée = %s (%s mm, %s g, %s h) agrandie à %s mm, loi d\'échelle puissance %s à %s ; à remplacer par le tranchage réel du fichier.'
                   % (ref['nom'], ref['hauteur_mm'], ref['masse_g'], ref['duree_h'], nb(haut_mm), e_lo, e_hi))
    prepa = _borne(spec.get('prepa_h'), 'prepa_h')
    finition = _borne(spec.get('finition_h'), 'finition_h')
    modele = _borne(spec.get('modele_h'), 'modele_h') or (Decimal(0), Decimal(0))
    for nom, v, lib in (('prepa_h', prepa, 'préparation du modèle'), ('finition_h', finition, 'finition')):
        if v is None:
            raise DevisPrixError('%s : heures de %s à donner (hypothèse signalée), jamais devinées par l\'outil.' % (nom, lib))
    hyp.append('Préparation %s–%s h et finition %s–%s h : hypothèses de l\'atelier (aucune mesure sur ce modèle).' % (nb(prepa[0]), nb(prepa[1]), nb(finition[0]), nb(finition[1])))
    if spec.get('licence_eur') in (None, ''):
        licence = Decimal(0)
        non_chiffre.append('Licence ou achat du modèle : non chiffrés (modèle supposé fourni par le client avec ses droits d\'impression).')
    else:
        licence = D(spec['licence_eur'])
    for c in spec.get('conditions') or []:
        cond.append(str(c))

    kg, elec, emb = D(t['filament_eur_kg']), D(t['electricite_eur_h']), D(t['emballage_eur'])
    taux, pertes_pct = D(t['taux_horaire_eur']), D(t['pertes_matiere_pct'])
    cot, marge = D(t['cotisations_pct']) / 100, D(t['marge_cible_pct']) / 100
    pas = t.get('arrondi_eur', 10)
    den = 1 - cot - marge
    if den <= 0:
        raise DevisPrixError('Cotisations + marge ≥ 100 % : tarifs incohérents')

    def scen(i):
        m = matiere[i] / 1000 * kg
        p = m * pertes_pct / 100
        e = machine[i] * elec
        h_prepa, h_fin, h_mod = prepa[i] * taux, finition[i] * taux, modele[i] * taux
        lig = [('Matière (filament)', m), ('Pertes et purges (+%s %%)' % nb(pertes_pct), p), ('Électricité machine', e),
               ('Emballage', emb), ('Préparation du modèle', h_prepa), ('Finition', h_fin), ('Création du modèle', h_mod), ('Licence du modèle', licence)]
        return lig, sum((v for _, v in lig), Decimal(0))
    lb, cb = scen(0)
    lh, ch = scen(1)
    postes = [{'poste': a, 'bas': str(x.quantize(Decimal('0.01'))), 'haut': str(y.quantize(Decimal('0.01')))} for (a, x), (_, y) in zip(lb, lh)]
    plancher = arrondi_haut(cb / (1 - cot), pas)
    bas = max(arrondi_haut(cb / den, pas), plancher)
    haut = max(arrondi_haut(ch / den, pas), bas)
    reco = min(max(arrondi((bas + haut) / 2, pas), bas), haut)
    par_heure_modele = arrondi_haut(taux / den, 1)
    if licence == 0:
        cond.append('Si LAB3D achète la licence ou crée le modèle : prix réel de la licence, ou %s par heure de création, en plus.' % eur(par_heure_modele))
    plafond = D(t.get('plafond_sans_accord_ht_eur') or 0)
    return {
        'regime_tva': regime, 'matiere_g': [str(matiere[0]), str(matiere[1])], 'machine_h': [str(machine[0]), str(machine[1])],
        'postes': postes, 'cout_bas': str(cb.quantize(Decimal('0.01'))), 'cout_haut': str(ch.quantize(Decimal('0.01'))),
        'cotisations_pct': str(D(t['cotisations_pct'])), 'marge_pct': str(D(t['marge_cible_pct'])),
        'prix': {'plancher': str(plancher), 'bas': str(bas), 'reco': str(reco), 'haut': str(haut)},
        'par_heure_modele': str(par_heure_modele), 'hypotheses': hyp, 'non_chiffre': non_chiffre, 'conditions': cond,
        'au_dessus_plafond': bool(plafond and haut > plafond), 'plafond_ht': str(plafond),
        'sources': t.get('sources', {}),
    }


def prix_texte(ht, regime):
    ht = Decimal(ht)
    if regime == 'franchise':
        return '%s (HT = TTC, TVA non applicable art. 293 B)' % eur(ht)
    return '%s HT (%s TTC)' % (eur(ht), eur((ht * Decimal('1.2')).quantize(Decimal('0.01'))))


def regle_libre(regime):
    """Format du montant libre : en franchise la mention HT/TTC est facultative (égaux) ; assujetti, elle est obligatoire."""
    nombre = r'\d{1,6}(?:[.,]\d{1,2})?'
    if regime == 'franchise':
        return r'(?i)%s ?(?:€|euros?)?(?: ?(?:HT|TTC))?' % nombre
    return r'(?i)%s ?(?:€|euros?)? ?(?:HT|TTC)' % nombre


def lire_montant(texte, regime):
    """Réponse libre → montant HT (Decimal). Assujetti : un TTC est converti à 20 %."""
    m = re.fullmatch(r'(?i)\s*(\d{1,6}(?:[.,]\d{1,2})?)\s*(?:€|euros?)?\s*(HT|TTC)?\s*', texte or '')
    if not m:
        raise DevisPrixError('Montant illisible : « %s »' % (texte or ''))
    v = D(m.group(1))
    if regime != 'franchise':
        if not m.group(2):
            raise DevisPrixError('Précise HT ou TTC')
        if m.group(2).upper() == 'TTC':
            v = (v / Decimal('1.2')).quantize(Decimal('0.01'))
    if v <= 0 or v > MONTANT_MAX:
        raise DevisPrixError('Montant hors limites')
    return v


# ------------------------------------------------------------------------------------------------ accès Compta
def _api():
    import mc_compta
    return mc_compta.call


def _refuse(path):
    if any(path.rstrip('/').endswith('/' + x) for x in INTERDITS):
        raise DevisPrixError('Action réservée à Thibaud : ' + path)


def appel(api, path, body=None, raw=False):
    _refuse(path)
    r = api(path, body, raw) if raw else api(path, body)
    if isinstance(r, dict) and (r.get('ok') is False or 'error' in r) and not raw:
        raise DevisPrixError('Compta : %s' % r.get('error', 'refusé'))
    if raw and isinstance(r, dict):
        raise DevisPrixError('Compta : %s' % r.get('error', 'PDF refusé'))
    return r


def resoudre_client(api, entity, client, demo):
    """→ ('id', client) | ('nouveau', None) | ('question', dict). Jamais de création ici."""
    if client.get('id'):
        return 'id', {'id': int(client['id']), 'name': client.get('nom') or client.get('name')}
    r = appel(api, '/api/compta/%s/client_chercher' % entity, {'q': client['nom'], 'demo': bool(demo)})
    cl = r.get('clients') or []
    if not cl:
        return 'nouveau', None
    if len(cl) > 1:
        return 'question', {'question': 'homonyme', 'candidats': cl, 'message': '%d clients correspondent à « %s ».' % (len(cl), client['nom'])}
    if r.get('niveau') == 'approchant':
        return 'question', {'question': 'client_incertain', 'candidats': cl, 'message': 'Client approchant : %s ?' % cl[0]['name']}
    return 'id', cl[0]


# ------------------------------------------------------------------------------------------------ lot « À toi »
def _aide(est, regime, client_nom, doc_prestation, hauteur_txt, recette=False):
    p = est['prix']
    cond = est['conditions']
    lignes = ['RECETTE DU NOUVEAU FLUX : ton choix teste le parcours (devis brouillon + PDF + brouillon de mail). Il ne valide pas le devis officiel et n\'envoie rien.'] if recette else []
    lignes += [
        'ESTIMATION CONDITIONNELLE : %s.' % ('; '.join(est.get('limites') or ['hypothèses non mesurées'])),
        'Fourchette conseillée %s à %s. Prix %s.' % (eur(Decimal(p['bas'])), eur(Decimal(p['haut'])), 'HT = TTC (franchise art. 293 B)' if regime == 'franchise' else 'HT, TTC = HT × 1,2'),
        'Base : machine %s–%s h, matière %s–%s g (+pertes), coût %s à %s.' % (
            nb(est['machine_h'][0]), nb(est['machine_h'][1]), nb(est['matiere_g'][0]), nb(est['matiere_g'][1]),
            eur(Decimal(est['cout_bas'])), eur(Decimal(est['cout_haut']))),
        'Prix = coût ÷ (1 − %s %% cotisations − %s %% marge). Port facturé à part, au coût réel.' % (nb(est['cotisations_pct']), nb(est['marge_pct'])),
    ]
    lignes += est['non_chiffre'] + cond
    if est['au_dessus_plafond']:
        lignes.append('Au-dessus de %s HT, la charte LAB3D exige ton accord spécifique : ce choix vaut cet accord.' % eur(Decimal(est['plafond_ht'])))
    lignes.append('Rien n\'est envoyé. Le devis reste brouillon : tu valides dans Compta, tu envoies toi-même.')
    return '\n'.join(lignes)


def proposer(entity, client, prestation, spec, mail, card, board='gona', demo=False, titre=None, api=None, regime=None, aujourdhui=None,
             hook_env=None):
    """Pose le lot « À toi ». Idempotent : même dossier = même lot (jamais deux). Retour : dict `statut` ∈ lot_pose | existe | question."""
    if entity not in ENTITE_BOITE:
        raise DevisPrixError('Entité inconnue : %s' % entity)
    api = api or _api()
    t = tarifs(entity)
    if regime is None:
        regime = appel(api, '/api/compta/%s?demo=%d' % (entity, 1 if demo else 0)).get('regime')
    regime = regime or 'franchise'
    mode, cl = resoudre_client(api, entity, client, demo)
    if mode == 'question':
        return dict(cl, ok=True, statut='question')
    if mode == 'nouveau' and not (client.get('email') and client.get('kind')):
        return {'ok': True, 'statut': 'question', 'question': 'client_absent', 'message': 'Client « %s » absent de %s : donne son nom complet, son e-mail et son type (particulier|pro) pour le créer à ton choix.' % (client['nom'], entity.upper())}
    boite = ENTITE_BOITE[entity]
    if mail:
        if mail.get('box', boite) != boite:
            raise DevisPrixError('Boîte « %s » interdite pour l\'entité %s (boîte %s).' % (mail['box'], entity, boite))
        if not mail.get('to'):
            raise DevisPrixError('Destinataire du mail manquant')
        if mode == 'id' and cl.get('email') and cl['email'].lower() != mail['to'].lower():
            raise DevisPrixError('Le destinataire (%s) ne correspond pas à l\'e-mail du client (%s).' % (mail['to'], cl['email']))
    est = estimer(spec, t, regime)
    est['limites'] = spec.get('limites') or []
    jour = aujourdhui or time.strftime('%Y%m%d')
    base = ('devis-%s-%s-%s' % (entity, slug(client['nom'], 24), jour))[:60]
    qcm = _qcm()
    chemin = qcm.QCM_DIR / 'sets' / (base + '.json')
    if chemin.exists():
        return {'ok': True, 'statut': 'existe', 'lot': base, 'fichier': str(chemin), 'prix': est['prix']}
    p = est['prix']
    sfx = ' (HT = TTC)' if regime == 'franchise' else ' HT'
    choix = [
        {'id': 'reco', 'label': '%s%s' % (eur(Decimal(p['reco'])), sfx), 'reco': True, 'ht': p['reco']},
        {'id': 'bas', 'label': '%s — bas de fourchette%s' % (eur(Decimal(p['bas'])), sfx), 'ht': p['bas']},
        {'id': 'haut', 'label': '%s — haut de fourchette%s' % (eur(Decimal(p['haut'])), sfx), 'ht': p['haut']},
        {'id': 'plancher', 'label': '%s — plancher, sans marge%s' % (eur(Decimal(p['plancher'])), sfx), 'ht': p['plancher']},
        {'id': 'autre', 'label': 'Autre montant…', 'other': True,
         'hint': 'ex. 950 €' if regime == 'franchise' else 'ex. 950 HT ou 1140 TTC'},
    ]
    item = {'id': 'prix', 'ordre': 1, 'duree': '20 s', 'question': 'Quel prix pour le devis de %s ?' % client['nom'],
            'aide': _aide(est, regime, client['nom'], prestation, spec.get('hauteur_mm'), bool(spec.get('recette'))), 'choices': choix,
            'other_re': regle_libre(regime), 'other_err': 'Un montant en euros, ex. 950' + ('' if regime == 'franchise' else ' HT ou TTC')}
    env = hook_env or {}
    py = sys.executable or '/usr/bin/python3'
    hook = ['/usr/bin/env'] + ['%s=%s' % kv for kv in sorted(env.items())] + [py, str(HERE / 'mc_compta.py'), 'devis-prix-hook', base]
    lot = {'id': base, 'titre': titre or 'Devis %s — %s' % (entity.upper(), client['nom']), 'card': card, 'board': board, 'hook': hook,
           'items': [item], 'devis': {'entity': entity, 'demo': bool(demo), 'base': base, 'client': dict(client, mode=mode, trouve=cl),
                                       'prestation': prestation, 'spec': spec, 'regime': regime, 'mail': mail, 'estimation': est,
                                       'revision': 1}}
    (qcm.QCM_DIR / 'sets').mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_suffix('.tmp')
    tmp.write_text(json.dumps(lot, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, chemin)
    _ecrire_etat(base, dict(_lire_etat(base), lot=base, entity=entity, demo=bool(demo), statut='attente_choix', cree=time.strftime('%Y-%m-%dT%H:%M:%S')))
    return {'ok': True, 'statut': 'lot_pose', 'lot': base, 'fichier': str(chemin), 'prix': est['prix'], 'regime': regime,
            'hypotheses': est['hypotheses'], 'non_chiffre': est['non_chiffre']}


# ------------------------------------------------------------------------------------------------ état (idempotence)
def _chemin_etat(base):
    return dossier(base) / 'etat.json'


def _lire_etat(base):
    try:
        return json.loads(_chemin_etat(base).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def _ecrire_etat(base, etat):
    p = _chemin_etat(base)
    tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps(etat, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, p)


class _verrou:
    def __init__(self, base):
        self.base = base

    def __enter__(self):
        self.f = open(dossier(self.base) / '.lock', 'w')
        fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        self.f.close()


def _lot(lot_id):
    s = next((x for x in _qcm()._sets() if x['id'] == lot_id), None)
    if not s or not isinstance(s.get('devis'), dict):
        raise DevisPrixError('Lot de devis introuvable : %s' % lot_id)
    return s


def _commenter(s, texte):
    card, board = s.get('card'), s.get('board') or 'default'
    if card and _qcm().CARD_RE.fullmatch(str(card)):
        try:
            _qcm()._cli('--board', board, 'comment', card, '--author', 'mission-control', texte[:900])
        except Exception:      # noqa: BLE001 — simple trace
            pass


# ------------------------------------------------------------------------------------------------ PDF, mail, contrôles
def texte_pdf(data):
    try:
        r = subprocess.run(['pdftotext', '-layout', '-', '-'], input=data, capture_output=True, timeout=30)
        return r.stdout.decode('utf-8', 'replace') if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def _chiffres(s):
    return re.sub(r'[\s\u00a0\u202f]', '', s)


def corps_mail(s, d, montant_ttc_txt, client_nom):
    cfg = (s['devis'].get('mail') or {})
    tpl = cfg.get('body') or ''
    if not tpl:
        tpl = ('Bonjour {prenom},\n\nVeuillez trouver ci-joint notre devis ({prestation}) : {montant}.\n'
               'Le port est facturé à part, au coût réel.\n\nBien cordialement,\nThibaud — {entite}\n')
    prenom = (client_nom or '').split(' ')[0] or 'Bonjour'
    return tpl.replace('{prenom}', prenom).replace('{client}', client_nom or '').replace('{montant}', montant_ttc_txt) \
              .replace('{prestation}', s['devis']['prestation']).replace('{entite}', s['devis']['entity'].upper())


def construire_message(dest, sujet, corps, pdf, nom_pdf, in_reply_to=None, expediteur=None):
    m = EmailMessage()
    if expediteur:
        m['From'] = expediteur
    m['To'] = dest
    m['Subject'] = sujet
    m['Date'] = formatdate(localtime=True)
    m['Message-ID'] = make_msgid(domain='gona.local')
    if in_reply_to:
        m['In-Reply-To'] = in_reply_to
        m['References'] = in_reply_to
    m.set_content(corps, charset='utf-8')
    m.add_attachment(pdf, maintype='application', subtype='pdf', filename=nom_pdf)
    return m


def analyser_message(raw):
    """Structure relue d'un message (même format que `mail_hub.py show`)."""
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    parts = []
    for p in msg.walk():
        if p.is_multipart():
            continue
        data = p.get_payload(decode=True) or b''
        parts.append({'type': p.get_content_type(), 'filename': p.get_filename(), 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
    corps = msg.get_body(preferencelist=('plain',))
    return {'from': str(msg['From'] or ''), 'to': str(msg['To'] or ''), 'cc': str(msg['Cc'] or ''), 'bcc': str(msg['Bcc'] or ''), 'subject': str(msg['Subject'] or ''),
            'message_id': str(msg['Message-ID'] or ''), 'in_reply_to': str(msg['In-Reply-To'] or ''), 'parts': parts,
            'body': corps.get_content() if corps else ''}


def controle_mime(info, attendu):
    """Liste des écarts (vide = conforme) entre le message relu et ce qui était voulu."""
    e = []
    if info['to'].strip().lower() != attendu['to'].lower():
        e.append('destinataire %s ≠ %s' % (info['to'], attendu['to']))
    if info.get('cc') or info.get('bcc'):
        e.append('Cc/Cci présents')
    if info['subject'] != attendu['subject']:
        e.append('objet différent')
    if attendu.get('in_reply_to') and info['in_reply_to'] != attendu['in_reply_to']:
        e.append('In-Reply-To différent')
    if attendu.get('from') and attendu['from'].lower() not in info['from'].lower():
        e.append('expéditeur %s ≠ %s' % (info['from'], attendu['from']))
    pdfs = [p for p in info['parts'] if p['type'] == 'application/pdf']
    if len(pdfs) != 1 or len(info['parts']) != 2:
        e.append('pièces : attendu 1 texte + 1 PDF, trouvé %s' % [p['type'] for p in info['parts']])
    else:
        p = pdfs[0]
        if p['filename'] != attendu['nom_pdf']:
            e.append('nom du PDF %s' % p['filename'])
        if p['sha256'] != attendu['pdf_sha']:
            e.append('PDF joint ≠ PDF du devis (empreinte)')
    if attendu['montant_txt'] not in info['body']:
        e.append('montant absent du texte du mail')
    return e


def _mail_hub(*args):
    r = subprocess.run([sys.executable if sys.executable.endswith('python3') else '/usr/bin/python3', str(MAIL_HUB)] + list(args),
                       capture_output=True, text=True, timeout=120)
    if r.returncode:
        raise DevisPrixError('mail_hub %s : %s' % (args[0], (r.stdout or r.stderr)[-300:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def deposer_brouillon(box, msg, demo, rep):
    """Dépose le brouillon (jamais d'envoi). Démo : fichier .eml dans le dossier du lot, aucune boîte touchée.
    → (info relue, référence)."""
    raw = msg.as_bytes(policy=policy.SMTP)
    if demo:
        f = rep / ('brouillon-%s.eml' % hashlib.sha256(raw).hexdigest()[:10])
        f.write_bytes(raw)
        return analyser_message(raw), {'box': 'demo', 'folder': str(f), 'message_id': str(msg['Message-ID'])}
    eml = rep / 'a-deposer.eml'
    eml.write_bytes(raw)
    ref = _mail_hub('append-eml', '--box', box, '--file', str(eml))
    if not ref.get('verified'):
        raise DevisPrixError('Brouillon non retrouvé dans la boîte %s' % box)
    return _mail_hub('show', '--box', box, '--message-id', ref['message_id']), ref


def retirer_brouillon(box, ref, demo):
    """Corbeille (récupérable) de NOTRE ancien brouillon, par Message-ID exact."""
    if not ref:
        return
    if demo or ref.get('box') == 'demo':
        try:
            Path(ref['folder']).rename(Path(ref['folder']).with_suffix('.remplace'))
        except OSError:
            pass
        return
    _mail_hub('trash', '--box', box, '--message-id', ref['message_id'])


# ------------------------------------------------------------------------------------------------ matérialisation
def _marqueur(base):
    return '[devis-prix:%s]' % base


def _trouver_doc(api, entity, base, demo):
    r = appel(api, '/api/compta/%s?demo=%d' % (entity, 1 if demo else 0))
    for d in r.get('docs') or []:
        pi = d.get('prep_info') or {}
        if d.get('type') == 'devis' and _marqueur(base) in (pi.get('phrase') or ''):
            return d['id']
    return None


def _materialiser(s, montant_ht, api, deposer=deposer_brouillon, retirer=retirer_brouillon, forcer=False):
    """Crée/corrige le devis, produit PDF + brouillon de mail. `montant_ht` None = garder le prix actuel du document (actualisation)."""
    dv = s['devis']
    entity, demo, base = dv['entity'], bool(dv['demo']), dv['base']
    etat = _lire_etat(base)
    cfg = dv.get('mail') or {}
    box = cfg.get('box') or ENTITE_BOITE[entity]
    if box != ENTITE_BOITE[entity]:
        raise DevisPrixError('Boîte %s interdite pour %s' % (box, entity))
    cl = dv['client']
    doc_id = etat.get('doc_id') or _trouver_doc(api, entity, base, demo)
    corrections = []
    if doc_id is None:
        if montant_ht is None:
            raise DevisPrixError('Aucun devis à actualiser : le prix n\'a pas encore été choisi')
        mode, trouve = resoudre_client(api, entity, cl, demo)
        if mode == 'question':
            raise DevisPrixError('Client ambigu : %s' % trouve['message'])
        body = {'prestation': dv['prestation'], 'montant': str(montant_ht), 'phrase': '%s Prix choisi par Thibaud dans À toi.' % _marqueur(base),
                'demo': demo, 'notes': (dv.get('spec', {}).get('notes') or '')}
        if dv.get('spec', {}).get('delai'):
            body['delai'] = dv['spec']['delai']
        if mode == 'id':
            body['client_id'] = trouve['id']
        else:
            body['nouveau_client'] = {'name': cl['nom'], 'kind': cl.get('kind') or 'particulier', 'email': cl.get('email', '')}
        r = appel(api, '/api/compta/%s/devis_vocal' % entity, body)
        if r.get('statut') != 'brouillon_pret':
            raise DevisPrixError('Devis non créé : %s' % r.get('message', r.get('statut')))
        doc_id = r['id']
        corrections.append('devis créé')
    d = appel(api, '/api/compta/%s/doc/%d' % (entity, doc_id))
    if montant_ht is not None:
        actuel = Decimal(d['ht_c']) / 100
        if actuel != Decimal(montant_ht):
            if d['status'] != 'brouillon':
                raise DevisPrixError('Le devis est déjà %s : le prix ne se change plus ici' % d['status'])
            if len(d['lines']) != 1:
                raise DevisPrixError('Le devis a %d lignes : corrige le prix à la main dans Compta' % len(d['lines']))
            r = appel(api, '/api/compta/%s/devis_corriger' % entity, {'id': doc_id, 'montant': str(montant_ht)})
            corrections += r.get('modifications') or []
            d = appel(api, '/api/compta/%s/doc/%d' % (entity, doc_id))
    ttc = Decimal(d['ttc_c']) / 100
    ht = Decimal(d['ht_c']) / 100
    client = d.get('client') or {}
    dest = cfg.get('to') or client.get('email')
    if not dest:
        raise DevisPrixError('Aucune adresse de destinataire')
    if client.get('email') and cfg.get('to') and client['email'].lower() != cfg['to'].lower():
        raise DevisPrixError('Le destinataire du mail (%s) diffère de l\'e-mail du client (%s)' % (cfg['to'], client['email']))
    pdf = appel(api, '/api/compta/%s/pdf/%d' % (entity, doc_id), raw=True)
    if not pdf.startswith(b'%PDF'):
        raise DevisPrixError('PDF invalide reçu de Compta')
    sha = hashlib.sha256(pdf).hexdigest()
    texte = texte_pdf(pdf)
    montant_pdf = '%s,%02d' % (int(ttc), int((ttc * 100) % 100))
    pdf_ok = None if texte is None else (_chiffres(montant_pdf) in _chiffres(texte))
    if pdf_ok is False:
        raise DevisPrixError('Le montant %s € est introuvable dans le PDF généré' % montant_pdf)
    statut_doc = d['number'] or 'brouillon'
    nom_pdf = 'devis-%s-%s-%s.pdf' % (entity, slug(client.get('name') or cl['nom'], 24), re.sub(r'[^A-Za-z0-9_-]', '_', statut_doc) + ('' if d['number'] else '-apercu'))
    rep = dossier(base)
    (rep / nom_pdf).write_bytes(pdf)
    cle = '%s|%s|%s' % (doc_id, ttc, sha)
    if not forcer and etat.get('brouillon_mail', {}).get('cle') == cle:
        etat.update(statut='brouillon_pret', dernier='inchange')
        _ecrire_etat(base, etat)
        return dict(etat, resultat='inchange')
    if d['tva_regime'] == 'franchise':
        montant_txt = '%s (TVA non applicable, art. 293 B du CGI)' % eur(ttc)
    else:
        montant_txt = '%s HT, soit %s TTC' % (eur(ht), eur(ttc))
    sujet = cfg.get('subject') or 'Devis %s' % dv['prestation']
    corps = corps_mail(s, d, montant_txt, client.get('name') or cl['nom'])
    exped = {'lab3d': 'contact@lab3d.fr', 'arpagona': 'contact@arpagona.com'}[entity]
    msg = construire_message(dest, sujet, corps, pdf, nom_pdf, cfg.get('in_reply_to'), expediteur=None if not demo else 'demo@example.invalid')
    info, ref = deposer(box, msg, demo, rep)
    ecarts = controle_mime(info, {'to': dest, 'subject': sujet, 'in_reply_to': cfg.get('in_reply_to'), 'nom_pdf': nom_pdf, 'pdf_sha': sha,
                                  'montant_txt': montant_txt, 'from': 'demo@example.invalid' if demo else exped})
    if ecarts:
        raise DevisPrixError('Brouillon de mail non conforme : ' + '; '.join(ecarts))
    ancien = etat.get('brouillon_mail')
    if ancien and ancien.get('ref'):
        retirer(box, ancien['ref'], demo)
    historique = etat.get('historique', []) + [{'ts': time.strftime('%Y-%m-%dT%H:%M:%S'), 'doc': doc_id, 'ttc': str(ttc), 'pdf_sha': sha,
                                                'message_id': ref['message_id'], 'modifications': corrections}]
    etat.update(statut='brouillon_pret', entity=entity, demo=demo, doc_id=doc_id, ht=str(ht), ttc=str(ttc), pdf=str(rep / nom_pdf), pdf_sha=sha,
                pdf_texte_verifie=pdf_ok, dest=dest, box=box, sujet=sujet, mime_ok=True,
                brouillon_mail={'cle': cle, 'ref': ref, 'nom_pdf': nom_pdf}, historique=historique[-20:], dernier='cree' if not ancien else 'remplace')
    etat.pop('erreur', None)
    _ecrire_etat(base, etat)
    return dict(etat, resultat=etat['dernier'], modifications=corrections)


def _reponse(s):
    rep = _qcm()._answers().get((s['id'], 'prix'))
    return rep


def appliquer(lot_id, api=None, **kw):
    """Hook du lot de prix : lit le choix de Thibaud, applique dans Compta, produit PDF + brouillon de mail. Idempotent."""
    api = api or _api()
    s = _lot(lot_id)
    dv = s['devis']
    base = dv['base']
    with _verrou(base):
        rep = _reponse(s)
        if not rep:
            return {'ok': True, 'statut': 'attente_choix'}
        item = s['items'][0]
        ch = next((c for c in item['choices'] if c['id'] == rep['choice']), None)
        if not ch:
            raise DevisPrixError('Choix inconnu')
        try:
            ht = Decimal(ch['ht']) if ch.get('ht') else lire_montant(rep.get('other'), dv['regime'])
            etat = _lire_etat(base)
            avant = etat.get('ttc')
            r = _materialiser(s, ht, api, **kw)
            if r.get('resultat') != 'inchange':
                _commenter(s, 'Prix choisi : %s (devis brouillon n° interne %s, rien envoyé). Brouillon de mail avec PDF prêt dans la boîte %s pour %s%s.'
                           % (eur(Decimal(r['ttc'])), r['doc_id'], r['box'], r['dest'], '' if not avant else ' (ancien prix %s, ancien brouillon à la corbeille)' % eur(Decimal(avant))))
                _lot_suite(s, r)
            return dict(r, ok=True)
        except Exception as e:      # noqa: BLE001 — l'erreur doit rester visible sur la carte et dans l'état
            etat = _lire_etat(base)
            etat.update(statut='erreur', erreur=str(e)[:300])
            _ecrire_etat(base, etat)
            _commenter(s, 'Devis non appliqué : %s. Rien n\'est envoyé. Réessai : bouton « Relancer » du lot, ou mc_compta.py devis-prix-actualiser %s.' % (str(e)[:300], lot_id))
            raise


def actualiser(lot_id, api=None, **kw):
    """Après validation humaine dans Compta : regénère PDF et brouillon à partir du document tel qu'il est (prix inchangé)."""
    api = api or _api()
    s = _lot(lot_id)
    with _verrou(s['devis']['base']):
        return dict(_materialiser(s, None, api, **kw), ok=True)


# ------------------------------------------------------------------------------------------------ suite (envoi par Thibaud)
def _lot_suite(s, r):
    qcm = _qcm()
    dv = s['devis']
    suite_id = dv['base'] + '-suite-%d' % dv.get('revision', 1)
    chemin = qcm.QCM_DIR / 'sets' / (suite_id + '.json')
    if chemin.exists():
        return
    mail = dv.get('mail') or {}
    regime_txt = 'HT = TTC' if dv['regime'] == 'franchise' else 'HT'
    item = {'id': 'suite', 'ordre': 1, 'duree': '5 s',
            'question': 'Devis de %s : brouillon de mail prêt (%s). Et maintenant ?' % (dv['client']['nom'], eur(Decimal(r['ttc']))),
            'aide': 'Boîte %s, à %s, PDF joint (aperçu marqué BROUILLON, %s). Rien n\'est envoyé. Valide le devis dans Compta, puis relance « actualiser » pour le PDF à jour ; l\'envoi du mail est à toi.'
                    % (r['box'], r['dest'], regime_txt),
            'choices': [{'id': 'envoi', 'label': 'Je valide et j\'envoie moi-même', 'reco': True},
                        {'id': 'prix', 'label': 'Changer le prix'},
                        {'id': 'plus_tard', 'label': 'Pas maintenant'}]}
    hook = list(s['hook'])
    hook[-2:] = ['devis-prix-suite-hook', suite_id]
    lot = {'id': suite_id, 'titre': 'Suite devis — %s' % dv['client']['nom'], 'card': s.get('card'), 'board': s.get('board'), 'hook': hook,
           'items': [item], 'devis': {'base': dv['base'], 'parent': s['id'], 'revision': dv.get('revision', 1)}}
    tmp = chemin.with_suffix('.tmp')
    tmp.write_text(json.dumps(lot, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, chemin)


def suite(lot_id):
    """Hook du lot « suite » : « Changer le prix » rouvre un lot de prix (même devis, même estimation) ; rien n'est envoyé."""
    qcm = _qcm()
    s = next((x for x in qcm._sets() if x['id'] == lot_id), None)
    if not s:
        raise DevisPrixError('Lot introuvable')
    rep = qcm._answers().get((lot_id, 'suite'))
    if not rep:
        return {'ok': True, 'statut': 'attente'}
    base = s['devis']['base']
    parent = next((x for x in qcm._sets() if x['id'] == s['devis']['parent']), None)
    with _verrou(base):
        etat = _lire_etat(base)
        if rep['choice'] == 'prix':
            rev = s['devis']['revision'] + 1
            nid = '%s-r%d' % (base, rev)
            chemin = qcm.QCM_DIR / 'sets' / (nid + '.json')
            if not chemin.exists() and parent:
                lot = json.loads(json.dumps(parent))
                lot['id'] = nid
                lot['titre'] = parent['titre'] + ' (nouveau prix)'
                lot['hook'][-1] = nid
                lot['devis']['revision'] = rev
                chemin.write_text(json.dumps(lot, ensure_ascii=False, indent=1), encoding='utf-8')
            etat['suite'] = 'changer_prix'
            _commenter(s, 'Nouveau choix de prix demandé dans À toi (lot %s). Rien n\'est envoyé.' % nid)
        elif rep['choice'] == 'envoi':
            etat['suite'] = 'envoi_par_thibaud'
            _commenter(s, 'Thibaud va valider le devis dans Compta et envoyer lui-même le brouillon de mail. Rien n\'est envoyé par GONA.')
        else:
            etat['suite'] = 'plus_tard'
        _ecrire_etat(base, etat)
    return {'ok': True, 'suite': etat['suite']}


def etat_lot(lot_id):
    s = _lot(lot_id)
    e = _lire_etat(s['devis']['base'])
    return {k: e.get(k) for k in ('statut', 'doc_id', 'ht', 'ttc', 'dest', 'box', 'sujet', 'pdf', 'pdf_sha', 'mime_ok', 'pdf_texte_verifie', 'erreur', 'suite', 'dernier')}
