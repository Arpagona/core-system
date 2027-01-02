#!/usr/bin/env python3
"""Sort une carte du triage causé par la boucle needs_input. À lancer avec le Python du dépôt Hermes (venv).

    qcm_reprise_triage.py <kanban.db> <carte> <id_événement_attendu>

Même écriture que la reprise manuelle historique : `kanban_db.specify_triage_task` sans titre, corps ni responsable (aucune
réécriture par LLM, rien d'autre ne change), qui passe la carte en `todo` puis `ready` si ses parents sont terminés.
Revérifie l'état dans la même session, juste avant d'écrire. Sortie : une ligne JSON ; code 0 seulement si la carte a bougé.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kanban_attente


def main(argv):
    if len(argv) != 4:
        print(json.dumps({'ok': False, 'error': 'usage'})); return 2
    db, card, expected = Path(argv[1]), argv[2], int(argv[3])
    from hermes_cli import kanban_db as kb
    from hermes_cli import kanban_db_connect as kbc
    conn = kbc.connect(db)
    try:
        d = kanban_attente.diagnostic(conn, card)
        if d['mode'] != 'triage' or d['event'] != expected:
            print(json.dumps({'ok': False, 'error': 'état changé : ' + (d['why'] or 'autre événement d’attente')})); return 3
        if not kb.specify_triage_task(conn, card, author='mission-control'):
            print(json.dumps({'ok': False, 'error': 'la carte a quitté le triage entre-temps'})); return 4
        row = conn.execute('select status from tasks where id=?', (card,)).fetchone()
        print(json.dumps({'ok': True, 'status': row[0]})); return 0
    finally:
        conn.close()


if __name__ == '__main__':
    sys.exit(main(sys.argv))
