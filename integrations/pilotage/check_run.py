"""Publish real verification signals on one personal dossier. No HTTP write endpoint."""
import argparse
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
import fcntl


def main():
    p = argparse.ArgumentParser()
    p.add_argument('task'); p.add_argument('repo', type=Path); p.add_argument('directory', type=Path)
    a = p.parse_args()
    if not re.fullmatch(r't_[0-9a-f]{8,32}', a.task): p.error('ID de carte invalide')
    a.directory.mkdir(exist_ok=True, parents=True, mode=0o700)
    lock = (a.directory / (a.task + '.lock')).open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    events = []
    def record(state, action):
        now = int(time.time())
        if not events or events[-1]['label'] != action: events.append({'at':now,'label':action})
        with tempfile.NamedTemporaryFile(mode='w',dir=a.directory,delete=False) as f:
            json.dump(dict(task=a.task,state=state,at=now,label=action,events=events[-8:]),f)
        os.replace(f.name,a.directory/(a.task+'.json'))
    for label,cmd in [('Contrôle du JavaScript',['node','--check','web/app.js']),('Tests du serveur Mission Control',['python3','-m','unittest','discover','-s','tests'])]:
        record('run',label)
        with subprocess.Popen(cmd,cwd=a.repo) as child:
            while True:
                try: code=child.wait(timeout=3); break
                except subprocess.TimeoutExpired: record('run',label)
        if code:
            record('error','Échec : '+label); return code
    record('done','Contrôles Mission Control réussis'); return 0

if __name__=='__main__': raise SystemExit(main())
