# GONA Mission Control (alpha)

Interface web locale pour piloter un Hermes personnel : chat branché sur la vraie conversation Telegram, Kanban, décisions, voix.
Alpha : HTTP local uniquement (127.0.0.1), authentification par jeton, pas d'exposition réseau.

- `server.py` : serveur (port 8710), relais vers le gateway Hermes ; jeton lu dans `~/.hermes/profiles/<profil>/gona-mission-control/token` (jamais versionné).
- `web/` : interface (chat avec streaming SSE, commandes `/status` `/model` `/reasoning` `/help` `/new` `/stop` `/restart`, Kanban, voix).
- `gateway_live.py`, `gateway_new.py`, `bridge.py`, `gate.py` : liaison avec le gateway Hermes.
- `new-command/` : plugin Hermes `mc-new` (commande `/new` depuis Mission Control).
- `tests/` : `python3 -m unittest discover -s tests`.
- `arpagona-mission-control-alpha.service` : unité systemd `--user`.

Différent de `apps/mission-control-web` (variante Agent Core / Atlas, comptes multiples). Pas de secret dans ce dossier ; chemins et noms de profil à adapter.

## Échecs des tâches de fond

Le fil et les comptes rendus distinguent le plafond d'itérations du délai réel. Sans preuve du délai dans l'événement Hermes, l'essai est affiché comme interrompu, pas « hors délai ». Un échec enregistré après la clôture d'une carte encore terminée reste dans les journaux SQLite, mais ne déclenche pas de nouvelle alerte. Il n'est pas réaffiché dans les comptes rendus ni retransmis au prochain tour de chat. Les échecs antérieurs à la clôture restent visibles, et les alertes de coût suivent leur circuit séparé.
