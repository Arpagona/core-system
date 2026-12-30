"""Rattrapage d'une demande perdue AVANT le filet (cas réel 30/12/2026, chat.db 3930/3931).

Usage :
  python3 reparer_demande_perdue.py <submission> [--conv-alerte <id>] [--base <chat.db>] [--sans-carte]

Effet, une seule fois par message (idempotent) :
- remplace la notice anglaise du fil (« Operation interrupted… ») par la phrase française ;
- poste l'alerte « Demande non traitée » dans la conversation active (visible tout de suite dans Mission Control) ;
- crée la carte de suivi dans le board gona (message d'origine, clé d'idempotence `mc-demande-perdue-<submission>`).

Ne relance jamais le tour. N'écrit rien sur la base quand l'alerte existe déjà (`ajoute: false`).
"""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backend_api   # noqa: E402
import config        # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description='Rattrapage d’une demande perdue (alerte + carte + phrase française).')
    ap.add_argument('submission')
    ap.add_argument('--conv-alerte', default='', help='conversation où poster l’alerte (défaut : la conversation active)')
    ap.add_argument('--base', default=str(config.DATA_DIR / 'chat.db'))
    ap.add_argument('--sans-carte', action='store_true')
    a = ap.parse_args(argv)
    alert_conv = a.conv_alerte or None
    if alert_conv is None:
        c = sqlite3.connect(a.base, timeout=10)
        try:
            r = c.execute('select id from conversations where active=1 order by created desc limit 1').fetchone()
        finally:
            c.close()
        alert_conv = r[0] if r else None
    card = None
    if not a.sans_carte:
        import declencheur
        card = lambda titre, corps, cle: declencheur.creer_carte('gona', titre, corps, cle, priorite=5)
    out = backend_api.repair_lost_demand(a.base, a.submission, alert_conv=alert_conv, card=card)
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
