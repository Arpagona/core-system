"""Instantanés locaux pour sunset_captures.mjs. Sortie à passer directement par tube.

Le pilote ne conserve que la mission demandée, des références de clôture et
les indicateurs nécessaires aux compteurs. Vérifier la mission avant capture.
"""
import json
import sys
import time

import atelier_projection as ap
import atelier_sunset as sunset

if __name__ == '__main__':
    config = ap.Config.defaut()
    now = time.time()
    snapshot = sunset.reel(ap.Registre(config, 'gona'), now)
    key = 'gona/' + sys.argv[1]
    if not any(t['key'] == key and t['zone'] == 'production' for t in snapshot['taches']):
        raise SystemExit('Mission de référence absente de Production')
    for index, t in enumerate(snapshot['taches']):
        if t['key'] == key:
            continue
        if t['zone'] == 'termine':
            t['titre'] = 'Résultat Kanban · titre masqué'
            for name in ('suite', 'objectif', 'etapes', 'motif'):
                t.pop(name, None)
        else:
            minimal = {k: t[k] for k in ('zone', 'statut', 'bloque', 'resultat')}
            minimal.update(key=str(index), titre='Dossier masqué', journal=[])
            snapshot['taches'][index] = minimal
    print(json.dumps([snapshot, sunset.demo(now)]))
