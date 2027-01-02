"""Banc : sandbox.py + sortie PipeWire jetable (GONA_MC_RYZEN_TARGET) ; l'état « occupé » est neutralisé
(un appel réel peut tourner sur le poste). Usage : GONA_MC_RYZEN_TARGET=<nœud> python3 sandbox_ryzen.py 8746"""
import runpy, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import ryzen_audio
ryzen_audio.busy_reason = lambda dump=None: None
runpy.run_path(str(Path(__file__).with_name('sandbox.py')), run_name='__main__')
