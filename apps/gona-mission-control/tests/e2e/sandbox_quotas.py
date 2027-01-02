"""Banc « quotas OpenAI » : MC jetable (port en argument) branché, selon QUOTAS_MODE, sur
 - reel  : la vraie source (Hermes gpt5, lecture seule, cache jetable) ;
 - panne : un lecteur qui échoue (indisponibilité explicite attendue).
Usage : QUOTAS_MODE=reel python3 sandbox_quotas.py 8771"""
import os, sys, tempfile
from pathlib import Path
mode = os.environ.get('QUOTAS_MODE', 'reel')
cache = Path(tempfile.mkdtemp(prefix='mc-quotas-', dir=os.environ.get('TMPDIR'))) / 'quotas.json'
agent = os.environ.get('GONA_MC_QUOTAS_AGENT_DIR', str(Path.home() / '.openclaw/workspace/hermes-agent'))
py = os.environ.get('GONA_MC_QUOTAS_PYTHON', agent + '/venv/bin/python')
os.environ.update(GONA_MC_QUOTAS='1', GONA_MC_QUOTAS_CACHE=str(cache), GONA_MC_QUOTAS_AGENT_DIR=agent,
                  GONA_MC_QUOTAS_PYTHON=('/bin/false' if mode == 'panne' else py),
                  GONA_MC_QUOTAS_HOME=os.environ.get('GONA_MC_QUOTAS_HOME', str(Path.home() / '.hermes/profiles/gpt5')))
exec(compile(open(Path(__file__).with_name('sandbox.py')).read(), 'sandbox.py', 'exec'))
