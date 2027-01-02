"""Onglet « Marché » : lecture privée de la vue calculée par `marche_engine` (observatoire Intelligence marché).

Aucune donnée personnelle dans ce module ni dans Git : la vue, la base, le profil et le laboratoire vivent dans MARCHE_ROOT
(hors dépôt). Activation explicite côté serveur (GONA_MC_MARCHE=1) ; absent = routes 404 (Atlas : code seul, aucune donnée).
Aucune action externe : l'onglet lit, recalcule et enregistre le laboratoire (positionnements, attributions prouvées, TJM négociés).
"""
import json
from pathlib import Path

import marche_engine as E


class MarcheError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


class Marche:
    def __init__(self, root):
        self.root = Path(root)

    def vue(self):
        v = E.lire_json(self.root / 'vue.json')
        if not v:
            return {'enabled': True, 'vide': True, 'message': 'Aucune collecte enregistrée : lancer « marche.py collecter » ou attendre la veille de 18 h.'}
        return dict(v, enabled=True, vide=False)

    def synthese(self, kind, periode=None):
        if kind not in ('hebdo', 'mensuelle', 'alerte'):
            raise MarcheError(400, 'Type de synthèse inconnu')
        cx = E.connect(self.root)
        try:
            if periode:
                row = cx.execute('SELECT kind, periode, ts, md FROM syntheses WHERE kind=? AND periode=?', (kind, periode)).fetchone()
            else:
                row = cx.execute('SELECT kind, periode, ts, md FROM syntheses WHERE kind=? ORDER BY id DESC LIMIT 1', (kind,)).fetchone()
            hist = [dict(r) for r in cx.execute('SELECT kind, periode, ts FROM syntheses ORDER BY id DESC LIMIT 20')]
        finally:
            cx.close()
        return {'synthese': dict(row) if row else None, 'historique': hist}

    def recalculer(self):
        v = E.construire_vue(self.root)
        return {'ok': True, 'genere_le': v['genere_le']}

    def lab(self, op, b):
        try:
            if op == 'positionnement':
                E.lab_ajouter_positionnement(self.root, {k: (str(v)[:400] if isinstance(v, str) else v) for k, v in (b or {}).items()})
            elif op == 'attribuer':
                E.lab_attribuer(self.root, str(b.get('ref') or '')[:200], str(b.get('positionnement') or ''), str(b.get('preuve') or ''))
            elif op == 'negocie':
                tjm = b.get('tjm')
                E.lab_negocie(self.root, str(b.get('ref') or '')[:200], float(tjm) if isinstance(tjm, (int, float)) else None, str(b.get('note') or ''))
            else:
                raise MarcheError(404, 'Opération inconnue')
        except ValueError as e:
            raise MarcheError(400, str(e))
        return self.recalculer()
