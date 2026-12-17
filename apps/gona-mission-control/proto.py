"""Essai d'interface (prototype réversible), réservé au propriétaire.

Cinq éléments indépendants : menu, fermer (croix fixe), couleur, mouvement, relief.
Chacun a un état (actif ou non) et un verdict (essai, garde, retire). L'état est stocké côté serveur
pour suivre Thibaud d'un appareil à l'autre. Aucun effet sur l'ancienne interface : sans l'attribut
`data-px` posé par proto.js, le CSS du prototype ne s'applique pas.
Coupure complète : GONA_MC_PROTO=0 (aucun élément actif, route fermée).
"""
import json
import os
import time
from pathlib import Path

ELEMENTS = ('menu', 'fermer', 'couleur', 'mouvement', 'relief')
VERDICTS = ('essai', 'garde', 'retire')


class ProtoError(ValueError):
    pass


class Proto:
    def __init__(self, state_file, log_file, enabled=True):
        self.state_file = Path(state_file)
        self.log_file = Path(log_file)
        self.enabled = enabled

    def _default(self):
        return {'on': {k: True for k in ELEMENTS}, 'verdict': {k: 'essai' for k in ELEMENTS}, 'updated': None}

    def state(self):
        """État courant ; fichier absent ou illisible = essai complet (tous actifs, aucun verdict)."""
        base = self._default()
        if not self.enabled:
            return dict(base, on={k: False for k in ELEMENTS}, enabled=False)
        try:
            raw = json.loads(self.state_file.read_text(encoding='utf-8'))
            for k in ELEMENTS:
                if isinstance(raw.get('on', {}).get(k), bool):
                    base['on'][k] = raw['on'][k]
                if raw.get('verdict', {}).get(k) in VERDICTS:
                    base['verdict'][k] = raw['verdict'][k]
            base['updated'] = raw.get('updated')
        except (OSError, ValueError, AttributeError):
            pass
        base['enabled'] = True
        return base

    def update(self, on=None, verdict=None, who='owner', source=''):
        """Applique un changement partiel et journalise. Clés inconnues ou types invalides = refus."""
        if not self.enabled:
            raise ProtoError('Essai d\'interface désactivé')
        on = on or {}
        verdict = verdict or {}
        if not isinstance(on, dict) or not isinstance(verdict, dict):
            raise ProtoError('Requête invalide')
        for k, v in on.items():
            if k not in ELEMENTS or not isinstance(v, bool):
                raise ProtoError('Élément invalide')
        for k, v in verdict.items():
            if k not in ELEMENTS or v not in VERDICTS:
                raise ProtoError('Verdict invalide')
        cur = self.state()
        cur['on'].update(on)
        cur['verdict'].update(verdict)
        cur['updated'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
        out = {'on': cur['on'], 'verdict': cur['verdict'], 'updated': cur['updated']}
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_name(self.state_file.name + '.tmp')
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.state_file)
        try:
            self.log_file.parent.mkdir(parents=True, exist_ok=True)
            with open(self.log_file, 'a', encoding='utf-8') as f:
                f.write(json.dumps({'ts': cur['updated'], 'who': who, 'source': source[:40], 'on': on, 'verdict': verdict}, ensure_ascii=False) + '\n')
        except OSError:
            pass   # le journal est secondaire : l'état est déjà écrit
        cur['enabled'] = True
        return cur
