# Synchro fil Mission Control ↔ DM Telegram privé (GONA personnelle, opt-in)

Le fil Mission Control (chat.db, historique T1/T2) reste la source canonique. Le DM Telegram est une interface secondaire du même fil : même session Hermes, pas de second agent.

## Flux
- Entrant : la passerelle Hermes (seul consommateur Telegram) appelle le plugin `plugin/mc-telegram-sync` (`pre_gateway_dispatch`). Pour le texte du DM privé du propriétaire, il remet le message à `POST /api/telegram/inbound` (jeton local) puis la passerelle ne lance pas d'agent.
- Sortant : MC écrit dans une file persistante (`tg_outbox`) vidée par un fil d'exécution dédié via `sendMessage` (jamais `getUpdates`). Réponses de l'agent, comptes rendus T1/T2, notes de reply, écho des messages tapés dans MC.
- Anti-doublon : identifiant stable `tg-<chat>-<message>` (entrant) ; clé unique par message sortant.

## Activation (explicite)
`python3 telegram_sync.py enable` (exige un seul utilisateur dans `TELEGRAM_ALLOWED_USERS`) ; `disable` coupe. Sans activation : passthrough total, la passerelle fonctionne comme avant. Coupure d'urgence : `GONA_MC_TELEGRAM=0`.

## Limites
Médias, voix, documents, stickers, groupes et commandes natives (`/restart`, `/approve`…) restent traités par la passerelle (hors fil MC). Commandes mappées vers MC : `/new /stop /status /help /model /reasoning /seuil`. Fichiers joints des réponses : non envoyés (message « à ouvrir dans Mission Control »). MC injoignable : la passerelle traite le message comme avant. Après une coupure de plus de 5 min avec plus de 6 messages en attente : un seul message de reprise.

## Installation du plugin (important)
La passerelle multiplex garde un gestionnaire de plugins par profil. Le plugin doit donc être copié dans `~/.hermes/profiles/<profil GONA>/plugins/mc-telegram-sync` et activé avec `hermes -p <profil> plugins enable mc-telegram-sync`. Placé seulement dans `~/.hermes/plugins`, il n'est jamais appelé pour les messages du profil (cause du premier essai réel sans effet). `python3 telegram_sync.py status` signale un plugin absent ou non activé ; la passerelle journalise chaque décision (`mc-telegram-sync : remis à Mission Control` ou `passthrough (raison)`), sans contenu de message.
