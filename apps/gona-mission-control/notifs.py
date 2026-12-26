"""Pastilles du menu et lecture synchronisée (état partagé côté serveur, par utilisateur).

Deux signaux, jamais mélangés :
- « à traiter » (action) : calculé à la source (À toi, Tâches qui attendent, Relances, devis à valider). Il reste tant que
  la chose n'est pas résolue ; rien n'est stocké ici.
- « non lu » : uniquement les comptes rendus. L'état de lecture est stocké ici, par utilisateur et par identifiant stable
  du compte rendu (sa clé). Un compte rendu ouvert sur un appareil est lu sur tous les autres.

Lectures déjà faites : chaque appareil apporte une fois son ancien repère local (`seed`, « tout ce qui est plus ancien est vu »).
Le repère serveur est le plus récent de ceux reçus. Un premier appareil sans repère crée un repère provisoire (maintenant) qu'un
vrai repère plus ancien, venu d'un autre appareil, peut encore abaisser une fois.
Fenêtre : seuls les comptes rendus des WINDOW_DAYS derniers jours peuvent être « non lus » (jamais un historique entier).
Bibliothèque standard seulement.
"""
import json
import os
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path

WINDOW_DAYS = 21
MAX_KEYS = 400            # clés non lues renvoyées à l'interface (la fenêtre de 21 jours en contient bien moins)
MAX_BATCH = 200
SOURCE_TTL = 15.0         # les sources « à traiter » sont relues au plus toutes les 15 s (et aussitôt après une action)
INDEX_TTL = 3.0
VIEWS = ('pdca', 'tasks', 'relances', 'compta', 'reports')


def _user_ok(user):
    return isinstance(user, str) and 0 < len(user) <= 120


class Notifs:
    def __init__(self, db_path, report_index, sources=None, clock=time.time, window_days=WINDOW_DAYS):
        self.db_path = Path(db_path)
        self.report_index = report_index          # () -> [{'key','ts','task','empty'}]
        self.sources = dict(sources or {})        # vue -> () -> int (nombre à traiter) ; peut lever : la vue est alors omise
        self.clock = clock
        self.window = window_days * 86400
        self._lock = threading.Lock()
        self._conds = {}
        self._cache = {}                          # vue -> (échéance, valeur)
        self._gen = 0                             # change à chaque invalidation : une lecture commencée avant n'écrase jamais le cache
        self._index = (0.0, [])
        self._init_db()

    # ---- stockage -------------------------------------------------------------------------------------------------
    def _db(self):
        c = sqlite3.connect(str(self.db_path), timeout=10)
        c.row_factory = sqlite3.Row
        return c

    def _init_db(self):
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._db()) as c:
            c.executescript("""create table if not exists lu(user text not null, key text not null, ts real not null, device text,
                                 primary key(user, key));
                               create table if not exists meta(user text primary key, watermark real not null,
                                 provisional integer not null default 0, rev integer not null default 0);""")
            c.commit()
        try:
            os.chmod(self.db_path, 0o600)
        except OSError:
            pass

    def _cond(self, user):
        with self._lock:
            return self._conds.setdefault(user, threading.Condition())

    def _bump(self, c, user):
        c.execute('update meta set rev=rev+1 where user=?', (user,))
        cond = self._cond(user)
        with cond:
            cond.notify_all()

    def wait_change(self, user, timeout):
        cond = self._cond(user)
        with cond:
            cond.wait(timeout)

    # ---- repère initial -------------------------------------------------------------------------------------------
    def seed(self, user, seen):
        """Apporte l'ancien repère local d'un appareil. Renvoie True si l'état serveur a changé."""
        if not _user_ok(user):
            raise ValueError('Utilisateur invalide')
        try:
            seen = float(seen or 0)
        except (TypeError, ValueError):
            seen = 0.0
        now = self.clock()
        seen = seen if 0 < seen <= now + 60 else 0.0
        changed = False
        with closing(self._db()) as c:
            row = c.execute('select watermark, provisional from meta where user=?', (user,)).fetchone()
            if row is None:
                c.execute('insert into meta(user, watermark, provisional, rev) values(?,?,?,1)', (user, seen or now, 0 if seen else 1))
                changed = True
            elif row['provisional'] and seen:
                c.execute('update meta set watermark=?, provisional=0, rev=rev+1 where user=?', (seen, user)); changed = True
            elif seen > row['watermark']:
                c.execute('update meta set watermark=?, rev=rev+1 where user=?', (seen, user)); changed = True
            c.commit()
        if changed:
            cond = self._cond(user)
            with cond:
                cond.notify_all()
        return changed

    def _meta(self, c, user):
        row = c.execute('select watermark, rev from meta where user=?', (user,)).fetchone()
        if row is None:       # utilisateur jamais vu : repère provisoire = maintenant (aucun historique « non lu »)
            c.execute('insert or ignore into meta(user, watermark, provisional, rev) values(?,?,1,1)', (user, self.clock()))
            c.commit()
            row = c.execute('select watermark, rev from meta where user=?', (user,)).fetchone()
        return row['watermark'], row['rev']

    # ---- lecture ---------------------------------------------------------------------------------------------------
    def _reports(self):
        t = self.clock()
        if t - self._index[0] > INDEX_TTL:
            self._index = (t, list(self.report_index()))
        return self._index[1]

    def _unread(self, c, user, watermark):
        floor = max(watermark, self.clock() - self.window)
        cands = [i for i in self._reports() if not i.get('empty') and i['ts'] > floor]
        if not cands:
            return []
        read = {r['key'] for r in c.execute('select key from lu where user=?', (user,))}
        out = [i for i in cands if i['key'] not in read]
        out.sort(key=lambda i: -i['ts'])
        return out

    def _action(self, view):
        fn = self.sources.get(view)
        if fn is None:
            return None
        t = self.clock()
        hit = self._cache.get(view)
        if hit and hit[0] > t:
            return hit[1]
        gen = self._gen
        try:
            n = max(0, int(fn()))
        except Exception:
            return hit[1] if hit else None       # source en panne : on garde la dernière valeur connue, sinon la vue est omise
        if gen == self._gen:                      # sinon une action est survenue pendant la lecture : valeur peut-être périmée, non mémorisée
            self._cache[view] = (t + SOURCE_TTL, n)
        return n

    def invalidate(self):
        """Une action vient d'être faite (réponse, décision…) : les compteurs « à traiter » sont relus au prochain appel."""
        self._gen += 1
        self._cache.clear()
        self._index = (0.0, [])
        with self._lock:
            conds = list(self._conds.values())
        for cond in conds:                        # les flux SSE ouverts relisent aussitôt (sans attendre le filet de 4 s)
            with cond:
                cond.notify_all()

    def snapshot(self, user, views=None):
        if not _user_ok(user):
            raise ValueError('Utilisateur invalide')
        allowed = set(views) if views is not None else set(VIEWS)
        with closing(self._db()) as c:
            watermark, rev = self._meta(c, user)
            unread = self._unread(c, user, watermark) if 'reports' in allowed else []
        rub = {}
        for v in self.sources:
            if v in allowed and v != 'reports':
                n = self._action(v)
                if n:
                    rub[v] = {'action': n}
        if unread:
            rub['reports'] = {'unread': len(unread)}
        action = sum(r.get('action', 0) for r in rub.values())
        nb = sum(r.get('unread', 0) for r in rub.values())
        return {'rev': rev, 'rub': rub, 'unread': [i['key'] for i in unread[:MAX_KEYS]],
                'total': {'action': action, 'unread': nb, 'n': action + nb}}

    # ---- écriture --------------------------------------------------------------------------------------------------
    def mark_read(self, user, keys=None, task=None, everything=False, device=''):
        """Marque lus des comptes rendus connus (clé stable) ou tous ceux d'une carte. Les clés inconnues sont ignorées."""
        if not _user_ok(user):
            raise ValueError('Utilisateur invalide')
        known = {i['key']: i for i in self.report_index() if not i.get('empty')}
        self._index = (self.clock(), list(known.values()))
        want = set()
        if everything:
            with closing(self._db()) as c:
                wm, _ = self._meta(c, user)
            want |= {i['key'] for i in self._unread_view(user, wm)}
        if keys:
            if not isinstance(keys, (list, tuple)) or len(keys) > MAX_BATCH or not all(isinstance(k, str) and len(k) <= 200 for k in keys):
                raise ValueError('Clés invalides')
            want |= {k for k in keys if k in known}
        if task:
            if not isinstance(task, str) or len(task) > 64:
                raise ValueError('Carte invalide')
            want |= {k for k, i in known.items() if i.get('task') == task}
        now = self.clock()
        added = 0
        with closing(self._db()) as c:
            self._meta(c, user)
            for k in want:
                cur = c.execute('insert or ignore into lu(user,key,ts,device) values(?,?,?,?)', (user, k, now, str(device or '')[:40]))
                added += cur.rowcount
            if added:
                self._bump(c, user)
            c.commit()
        return added

    def unread_keys(self, user):
        """Clés des comptes rendus non lus (même règle que la pastille), sans calculer les compteurs « à traiter »."""
        if not _user_ok(user):
            raise ValueError('Utilisateur invalide')
        with closing(self._db()) as c:
            watermark, _ = self._meta(c, user)
            return [i['key'] for i in self._unread(c, user, watermark)][:MAX_KEYS]

    def _unread_view(self, user, wm):
        with closing(self._db()) as c:
            return self._unread(c, user, wm)
