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

## Navigateur partagé

Onglet « Navigateur » : un Chrome dédié tourne sur le Ryzen ; Thibaud le voit et le commande depuis tout poste où il ouvre
Mission Control, GONA agit dans les mêmes onglets.

- `navigateur_service.py` : service séparé (socket Unix 0600). Chrome est piloté par un tube privé, sans port CDP.
- `navigateur_filtre.py` : seul chemin de Chrome vers le réseau ; refuse les adresses internes, redirections comprises.
- `navigateur_page.js` : lecture de la page pour GONA, sans les champs secrets.
- `navigateur.py` et `server.py` : accès réservé au propriétaire, vérifié sur chaque route `/api/navigateur/*`, flux compris.
- `navigateur_cli.py` : commandes de GONA (`python3 navigateur_cli.py` affiche l'aide).

Règle de la main : tout geste de Thibaud la prend et arrête GONA ; seul le bouton « Rendre la main » la lui redonne. Elle est
appliquée dans le service, avant chaque caractère.

Désactivé par défaut. `GONA_MC_NAVIGATEUR=1` l'active, `GONA_MC_NAVIGATEUR_OWNERS` liste les comptes admis (par défaut ceux de
`GONA_MC_CANDIDATURES_OWNERS`). Unité : `deploy/ryzen/gona-navigateur.service`. Essai : `tests/e2e/navigateur_banc_e2e.py` puis
`tests/e2e/navigateur_e2e.mjs`.
