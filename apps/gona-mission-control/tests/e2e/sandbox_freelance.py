"""Banc isolé Freelance : Mission Control réel + boîte de banc (.eml, aucun envoi possible) + source COPIÉE.
Par défaut : données fictives (test_freelance.make_feed). FREE_SB_REAL=<profil Hermes> : copie jetable des vraies pistes
(cockpit/freelance + rapports .md cités), jamais modifiées à la source. Usage : python3 sandbox_freelance.py 8742. Jeton : « sandbox-token »."""
import os
import runpy
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tests'))

tmp = Path(tempfile.mkdtemp(prefix='mc-free-', dir=os.environ.get('TMPDIR')))
(tmp / 'token').write_text('sandbox-token')
os.environ.update(GONA_MC_TOKEN_FILE=str(tmp / 'token'), GONA_MC_LEGACY_TOKEN_FILE=str(tmp / 'token'))   # avant tout import de server
from test_freelance import make_feed  # noqa: E402
real = os.environ.get('FREE_SB_REAL')
if real:
    feed, docs = tmp / 'feed', tmp / 'profil'
    shutil.copytree(Path(real) / 'cockpit' / 'freelance', feed)
    (docs / 'reports').mkdir(parents=True)
    for f in (Path(real) / 'reports').glob('2026-12-14-*.md'):
        shutil.copy2(f, docs / 'reports' / f.name)
else:
    feed, docs = make_feed(tmp)
(Path(os.environ.get('TMPDIR', tempfile.gettempdir())) / 'sandbox-free-path.txt').write_text(str(tmp))
os.environ.update(GONA_MC_BACKEND='api', GONA_MC_DATA_DIR=str(tmp / 'data'), GONA_MC_TOKEN_FILE=str(tmp / 'token'),
                  GONA_MC_LEGACY_TOKEN_FILE=str(tmp / 'token'), GONA_MC_BRIDGE_KEY_FILE='', PORT=sys.argv[1] if len(sys.argv) > 1 else '8742',
                  GONA_MC_FREELANCE='1', GONA_MC_FREELANCE_MAIL='file:%s' % (tmp / 'boite'), GONA_MC_FREELANCE_FEED=str(feed),
                  GONA_MC_FREELANCE_DOCS=str(docs), GONA_MC_FREELANCE_BOX='arpagona', GONA_MC_FREELANCE_SIGNATURE='Prénom Test',
                  GONA_MC_PROFILE=str(tmp / 'profil'))
print('banc :', tmp, flush=True)
sys.argv = [str(ROOT / 'server.py')]
runpy.run_path(str(ROOT / 'server.py'), run_name='__main__')
