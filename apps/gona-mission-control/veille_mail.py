"""Édition seule. L'unique entrée vers le hook reste qcm.answer."""
import fcntl
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path


class Refus(ValueError):
    def __init__(self, msg, status=409):
        super().__init__(msg)
        self.status = status


def lire(path):
    return json.loads(path.read_text(encoding='utf-8'))


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + '\n').encode()


def empreinte(env, corps):
    # Contrat veille18.empreinte : conserver même les sauts de ligne finaux.
    data = [env.get('to'), env.get('subject'), corps, [Path(x).name for x in env.get('pj', [])]]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()[:16]


def index(profile, anciens=None):
    # L'identifiant QCM peut être tronqué par veille18.slug.
    try:
        offres = lire(profile / 'documents/veille18/offres.json')['offres']
        if anciens is not None:
            anciens.update(o['modif_carte'] for o in offres.values() if o.get('modif_carte') and o.get('canal') == 'mail')
        return {(o['decision']['set'], o['decision']['item']): k for k, o in offres.items()
                if o.get('decision') and o.get('canal') == 'mail' and disponible(o)}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def disponible(o):
    return o.get('statut') in ('propose', 'a_modifier') and not (o.get('envoi') or {}).get('message_id')


def remplacer(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)


def publier(changes):
    avant = {p: p.read_bytes() for p in changes}
    faits = []
    try:
        for p, contenu in changes.items():
            remplacer(p, contenu)
            faits.append(p)
    except OSError:
        for p in reversed(faits):
            remplacer(p, avant[p])
        raise


def dossier(profile, qdir, ident, answers, update=None):
    """Appelant sous verrou QCM. Même verrou ledger que le producteur."""
    if not isinstance(ident, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,100}', ident):
        raise Refus('Identifiant d’offre invalide.', 400)
    root = profile / 'documents/veille18'
    try:
        if root.resolve() != root or qdir.resolve() != qdir:
            raise Refus('Chemin non autorisé.')
        with open(root / '.ledger.lock', 'a', opener=lambda p, flags: os.open(p, flags | os.O_NOFOLLOW, 0o600)) as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            return _dossier(root, qdir, ident, answers, update)
    except Refus:
        raise
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
        raise Refus('Dossier incomplet ou inaccessible. Recharge la page.') from e


def _dossier(root, qdir, ident, answers, update):
    ledger = root / 'offres.json'
    folder = root / 'dossiers' / ident
    body, meta = folder / 'corps.txt', folder / 'envoi.json'
    if any(p.resolve() != p for p in (ledger, body, meta)):
        raise Refus('Chemin de dossier non autorisé.')
    data = lire(ledger)
    o = data['offres'].get(ident)
    if not o:
        raise Refus('Offre inconnue.', 400)
    if not disponible(o) or o.get('dossier') != str(folder) or o.get('canal') != 'mail':
        raise Refus('Ce mail a déjà été envoyé ou ne peut plus être modifié.')
    dec = o['decision']
    sid, iid = dec['set'], dec['item']
    if not re.fullmatch(r'veille-[a-z0-9_-]+', sid) or not iid.startswith('o-'):
        raise Refus('Lot invalide.')
    path = qdir / 'sets' / (sid + '.json')
    if path.resolve() != path:
        raise Refus('Chemin de lot non autorisé.')
    lot = lire(path)
    item = next((x for x in lot['items'] if x['id'] == iid), None)
    rep = answers.get((sid, iid))
    if not item or lot['id'] != sid or lot.get('ferme') or (rep and rep.get('choice') != 'modif'):
        raise Refus('Décision déjà prise ou lot fermé.')
    env = lire(meta)
    corps = body.read_text(encoding='utf-8')
    if env.get('message_id') or env.get('canal') != 'mail' or not env.get('to'):
        raise Refus('Mail déjà envoyé ou destinataire absent.')
    version = empreinte(env, corps)
    if version != dec['empreinte']:
        raise Refus('Le dossier a changé hors de l’éditeur. Nouvelle proposition nécessaire.')
    origine = dec.get('original_mail', {'subject': env['subject'], 'corps': corps})
    if update is not None:
        if set(update) - {'id', 'corps', 'subject', 'version'} or not {'corps', 'subject'}.intersection(update):
            raise Refus('Seuls le texte et l’objet sont modifiables.', 400)
        if update.get('version', version) != version:
            raise Refus('Mail modifié ailleurs. Copie tes changements et recharge la page.')
        sujet = update.get('subject', env['subject'])
        texte = update.get('corps', corps)
        if not isinstance(sujet, str) or not sujet.strip() or re.search(r'[\x00-\x1f]', sujet):
            raise Refus('Écris un objet sur une seule ligne.', 400)
        if not isinstance(texte, str) or not texte.strip() or '\x00' in texte:
            raise Refus('Le message ne peut pas être vide.', 400)
        corps = texte.replace('\r\n', '\n').replace('\r', '\n')
        env['subject'] = sujet
        version = empreinte(env, corps)
        dec.update(empreinte=version, original_mail=origine)
        o['statut'] = 'a_modifier'
        o.setdefault('historique', []).append(dict(ts=datetime.now().astimezone().isoformat(timespec='seconds'),
            statut='a_modifier', note='texte modifié par Thibaud dans À toi'))
        header = item['aide'].split('----- MESSAGE COMPLET -----')[0]
        pj = ', '.join(Path(x).name for x in env.get('pj', [])) or 'aucune'
        cible = f"À : {env['to']} (boîte {env['boite']}) · Objet : {sujet} · PJ : {pj}."
        header = re.sub(r'^À : .*$', lambda _: cible, header, flags=re.M)
        item['aide'] = (header + '----- MESSAGE COMPLET -----\n' + corps.strip() + '\n----- FIN -----')[:6000]
        publier({body: corps.encode(), meta: encode(env), path: encode(lot), ledger: encode(data)})
    return dict(id=ident, entreprise=o['entreprise'], poste=o['poste'], to=env['to'], subject=env['subject'],
                corps=corps, pj=[Path(x).name for x in env.get('pj', [])], statut=o['statut'], editable=True,
                original=origine, version=version, set=sid, item=iid)
