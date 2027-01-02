"""Banc isolé Candidatures : Mission Control réel + boîte mail de banc (dossiers .eml) + dossiers d'emploi FICTIFS.
Aucune donnée réelle (CAND_SB_MAIL=imap CAND_SB_BOX=yahoo : vraie boîte, sans envoi possible), aucune émission réseau (le module n'a aucun envoi). Usage : python3 sandbox_candidatures.py 8741
Écrit le dossier du banc dans <TMP>/sandbox-path.txt ; jeton : « sandbox-token »."""
import os
import runpy
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tests'))
from test_candidatures import make_source  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix='mc-cand-', dir=os.environ.get('TMPDIR')))
(tmp / 'token').write_text('sandbox-token')
make_source(tmp / 'emploi')
(Path(os.environ.get('TMPDIR', tempfile.gettempdir())) / 'sandbox-cand-path.txt').write_text(str(tmp))
os.environ.update(GONA_MC_BACKEND='api', GONA_MC_DATA_DIR=str(tmp / 'data'), GONA_MC_TOKEN_FILE=str(tmp / 'token'),
                  GONA_MC_LEGACY_TOKEN_FILE=str(tmp / 'token'), GONA_MC_BRIDGE_KEY_FILE='', PORT=sys.argv[1] if len(sys.argv) > 1 else '8741',
                  GONA_MC_CANDIDATURES='1', GONA_MC_CANDIDATURES_MAIL=os.environ.get('CAND_SB_MAIL', 'file:%s' % (tmp / 'boite')),
                  GONA_MC_CANDIDATURES_SOURCE=str(tmp / 'emploi'), GONA_MC_CANDIDATURES_BOX=os.environ.get('CAND_SB_BOX', 'perso'), GONA_MC_CANDIDATURES_FROM=os.environ.get('CAND_SB_FROM', ''),
                  GONA_MC_CANDIDATURES_SIGNATURE='Prénom Test', GONA_MC_PROFILE=str(tmp / 'profil'))
print('banc :', tmp, flush=True)
sys.argv = [str(ROOT / 'server.py')]
runpy.run_path(str(ROOT / 'server.py'), run_name='__main__')
