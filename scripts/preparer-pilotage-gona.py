"""Préparer le JS du client personnel, sans écriture dans son installation active.
Usage: python scripts/preparer-pilotage-gona.py app.js /chemin/candidat.js
Après revue et fusion, sauvegarder l’original puis installer le candidat à sa place.
"""
import argparse
from pathlib import Path

def prepare(src, module):
    mark = '$("detail-body").textContent = task.body || "Sans description.";'
    if 'Pilotage.show(task)' in src or src.count(mark) != 1:
        raise ValueError('Source déjà adaptée ou incompatible')
    return src.replace(mark, mark + '\n    Pilotage.show(task);') + '\n' + module

if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('source',type=Path); p.add_argument('candidate',type=Path); a=p.parse_args()
    module=Path(__file__).resolve().parents[1]/'apps/mission-control-web/pilotage.js'
    text=prepare(a.source.read_text(),module.read_text())
    with a.candidate.open('x') as out: out.write(text)
