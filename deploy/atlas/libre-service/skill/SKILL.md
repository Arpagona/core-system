---
name: brancher-un-outil
description: Use when the user asks to plug a tool into this agent (MCP server, API key, skill, plugin, script). Safe self-service with automatic rollback.
---
# Brancher un outil (libre-service sûr)

Tu peux ajouter tes outils toi-même, sans sudo. Un filet de sécurité remet la dernière config saine si ton agent ne repart pas.

## 1. Où mettre quoi (tout est dans `~/.hermes`, ton espace)
| Besoin | Où |
|---|---|
| Clé d'API / secret | `~/.hermes/.env` : ligne `NOM=valeur`. Ne jamais l'écrire dans config.yaml, ni la répéter dans le chat. |
| Serveur MCP | `~/.hermes/config.yaml`, section `mcp_servers` (voir modèle). |
| Skill | dossier `~/.hermes/skills/<catégorie>/<nom>/SKILL.md` |
| Plugin | dossier `~/.hermes/plugins/<nom>/` + `plugins.enabled` dans config.yaml |
| Script / projet | `~/workspace/` (ton dossier de travail) |

Modèle MCP (config.yaml) :
```yaml
mcp_servers:
  mon-outil:
    command: npx                      # ou /srv/agents/<toi>/workspace/venv/bin/python
    args: ["-y", "@scope/serveur-mcp"]
    env:
      MA_CLE: "valeur"                # ou lis-la depuis .env : le serveur hérite des variables nécessaires que tu déclares ici
```
Ajoute un bloc YAML valide, sans toucher au reste. Fais une copie `cp config.yaml config.yaml.avant` d'abord.

## 2. Outils disponibles (sans sudo)
- `node`, `npm`, `npx` (Node LTS) pour les serveurs MCP Node. Cache npm dans ton home.
- `python3 -m venv ~/workspace/venv` puis `~/workspace/venv/bin/pip install …`, ou `uv venv` / `uv pip install` / `uvx`.
- Limites du service : 1,5 Go de mémoire, 256 tâches, écriture seulement dans ton home et `/srv/arpagona/clients`.

## 3. Charger la nouvelle config = redémarrer, en 3 temps
1. `arpagona-outil verifier` : contrôle config.yaml + .env. Corrige jusqu'à « config OK ».
2. **Réponds d'abord** à l'utilisateur (dis-lui que tu redémarres et que tu reviens), puis lance `arpagona-outil redemarrer "ajout de <outil>"`. Le redémarrage a lieu **après la fin de ton tour de chat**, jamais pendant.
3. Au tour suivant : `arpagona-outil journal` doit finir par `OK : agent sain`. Teste l'outil, puis dis le résultat.

Limite : 6 redémarrages par heure.

## 4. Si ça casse
Avant chaque redémarrage, config.yaml et .env sont sauvegardés. Si ton agent n'est pas sain après 90 s :
- ta config fautive est gardée dans `/var/lib/arpagona-restart/<toi>/failed/<horodatage>/` (lecture seule) ;
- la **dernière config saine** est remise et l'agent redémarre tout seul ;
- le journal `~/.hermes/restart-log` dit ce qui s'est passé (`arpagona-outil journal 30`) → ligne `RESTAURÉ`.
Alors corrige ta config fautive (compare avec la copie dans `failed/`), puis redemande un redémarrage.

## 5. Réglages imposés (non modifiables)
Ces réglages sont remis automatiquement à chaque démarrage : toolset `arpagona` dans `platform_toolsets.api_server`, plugins `arpagona-core`, `arpagona-equipe`, `arpagona-mail`, `session-lifecycle`, et les variables `API_SERVER_*`, `ARPAGONA_*`, `HINDSIGHT_*` de `.env`. Ne les retire pas : ça ne sert à rien et ça ajoute du bruit dans le journal.

## 6. Garde-fous
- Tu ne redémarres que **ton** agent. Le compte d'un collègue n'est ni lisible ni redémarrable.
- Un outil qui envoie des mails, publie ou dépense de l'argent : demande l'accord de l'utilisateur avant le premier usage réel.
- Une clé ou un jeton collé dans le chat est à considérer comme exposé : propose de la renouveler.
