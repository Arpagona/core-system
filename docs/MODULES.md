# Prise à modules d'Agent Core

**Proposition** (Mael, 03/12/2026), à relire par Thibaud : ce n'est pas un contrat validé à trois.

Un module ajoute **un écran** à Agent Core (un bouton dans le menu et sa page) sans toucher au code du noyau.
C'est le point d'extension n° 5 (« Interface ») de [`INTEGRER-UNE-BRIQUE.md`](INTEGRER-UNE-BRIQUE.md), rendu branchable.
Les capacités de l'agent restent des outils Hermès (point n° 1).

- Sans module, Agent Core est **strictement identique** : même menu, mêmes 10 écrans du noyau.
- Le dossier des modules est **relu à chaque demande** : brancher ou débrancher ne demande pas de redémarrer.
- Un module **cassé** (réglage illisible, écran absent, nom interdit) est mis de côté avec sa raison ; le noyau et les autres modules continuent. (Cela vaut pour une erreur de réglage ; un module de confiance reste du code qui s'exécute dans la page.)
- L'écran d'un module s'affiche **dans un cadre**, mais ce cadre **n'isole pas** : même origine, mêmes droits que la personne connectée.
  **Un module est du code de confiance**, au même niveau que le noyau (il lit la page, appelle l'API avec la session, écrit comme elle).
- **Règle** : seuls des modules **relus par Thibaud et Maël** sont posés. Jamais de code tiers non relu.

## Format

Un module = un dossier dans le dossier des modules :

```
/etc/arpagona/modules/          ← ARPAGONA_MODULES_DIR (défaut : /etc/arpagona/modules)
  <id>/
    module.json                 le réglage du module (obligatoire)
    index.html                  son écran (nom réglable)
    …                           ses autres fichiers : .js, .css, .json, .svg, .png
```

Le nom du dossier est l'**identifiant** du module : minuscules, chiffres et tirets, 40 caractères au plus,
et jamais le nom d'un écran du noyau (`chat`, `kanban`, `missions`, `relances`, `memoire`, `drafts`,
`engagements`, `audit`, `settings`).

`module.json` :

| Champ | Obligatoire | Valeur | Défaut |
|---|---|---|---|
| `titre` | oui | le texte du bouton dans le menu (40 caractères au plus) | — |
| `ecran` | non | le fichier `.html` de l'écran, dans le dossier du module | `index.html` |
| `actif` | non | `true` ou `false` (`false` = débranché, comme si le dossier n'existait pas) | `true` |
| `ordre` | non | nombre ; les modules sont rangés par ordre, puis par identifiant | `100` |
| `groupe` | non | le titre de rubrique au-dessus du bouton dans le menu | `Modules` |

Tout autre champ est ignoré par le noyau : un module peut y garder ses propres réglages.
**Aucun secret** dans le dossier d'un module : ses fichiers, `module.json` compris, sont lisibles par tout compte connecté.

## Ce que fournit un module

- **Un écran** : une page HTML ordinaire, avec ses scripts et styles dans son dossier.
  Elle est servie à l'adresse `/modules/<id>/<fichier>` et affichée dans un cadre de la page d'Agent Core.
- **Rien d'autre côté noyau** : le module n'ajoute aucune route au serveur et aucun outil à l'agent.
  Son écran peut appeler l'API d'Agent Core comme l'interface du noyau (même session, en-tête `X-Arpagona: 1`
  sur les requêtes qui écrivent), avec les **mêmes droits** que la personne connectée.
- Les règles de sécurité de la page s'appliquent aussi à l'écran du module : il ne charge que des fichiers
  d'Agent Core (`default-src 'self'`), pas de script ni de service extérieur. Elles bloquent aussi le **style
  écrit dans le HTML** (`style="…"`, `<style>`) : le CSS va dans un fichier `.css` du module.

Ce que le noyau garantit :

- `GET /api/modules` (connecté) rend la liste : les modules actifs (`statut: "actif"`, `titre`, `groupe`, `ordre`,
  `ecran`), puis les modules mis de côté (`statut: "ignore"`, `raison`).
- Les fichiers d'un module ne sont servis qu'à un compte connecté, seulement si le module est actif,
  jamais en dehors de son dossier, et seulement pour les types `.html .css .js .json .svg .png`.
- Seul l'écran d'un module peut s'afficher dans un cadre, et seulement dans Agent Core lui-même
  (`X-Frame-Options: SAMEORIGIN`) ; tout le reste garde `DENY`.

Limites à connaître :

- **50 modules au plus** : au-delà (ordre alphabétique des dossiers), les suivants sont ignorés sans message.
- **Aucun lien symbolique** : un dossier-module, un `module.json` ou un fichier de module qui est un lien symbolique est refusé
  (le dossier de module est alors « ignoré » avec sa raison, le fichier rend 404). Chaque fichier est ouvert une seule fois, sans suivre de lien.
- Le dossier des modules doit appartenir à **root** et ne pas être inscriptible par d'autres : qui y écrit pose du code exécuté dans l'interface.

Pas encore là (à décider à trois) : des routes serveur propres à un module, et un droit d'accès par module.

## Brancher

Sur le serveur, avec les droits d'administration :

```sh
sudo install -d -m 755 /etc/arpagona/modules
sudo cp -r bonjour /etc/arpagona/modules/
sudo chmod -R a+rX /etc/arpagona/modules/bonjour
```

Puis recharger la page d'Agent Core : le bouton du module apparaît. Pas de redémarrage.

Le dossier et son contenu appartiennent à root (`sudo chown -R root:root /etc/arpagona/modules`) et ne sont pas inscriptibles par les autres.
Le service doit pouvoir **lire** le dossier (il tourne avec son propre compte). Pour un autre dossier,
régler `ARPAGONA_MODULES_DIR` dans l'environnement du service puis le redémarrer (une seule fois).

Vérifier : `GET /api/modules` (connecté) liste le module avec `"statut": "actif"`. S'il est `"ignore"`, la `raison` dit quoi corriger.

## Débrancher

Au choix :

- mettre `"actif": false` dans son `module.json` (le dossier reste, prêt à être rebranché) ;
- ou retirer le dossier : `sudo mkdir -p /root/modules-retires && sudo mv /etc/arpagona/modules/bonjour /root/modules-retires/` (rien n’est effacé).

Recharger la page : le bouton disparaît, et Agent Core revient au menu du noyau.

## Exemple

Le module d’essai « Bonjour » (fichiers prêts à copier : [`exemples/module-bonjour/`](exemples/module-bonjour/)) :

```
bonjour/
  module.json
  index.html
  bonjour.js
```

`module.json` :

```json
{ "titre": "Bonjour", "groupe": "Modules", "ordre": 10 }
```

`index.html` :

```html
<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><title>Bonjour</title></head>
<body>
  <h1>Bonjour</h1>
  <p id="qui">…</p>
  <script src="bonjour.js"></script>
</body></html>
```

`bonjour.js` (facultatif, montre l'appel à l'API d'Agent Core avec la session de la personne connectée) :

```js
fetch("/api/me").then(r => r.json()).then(me => {
  document.getElementById("qui").textContent = "Connecté : " + me.name;
});
```

Les scripts doivent être dans des fichiers `.js` du module : la sécurité de la page refuse le code écrit
directement dans le HTML.

Résultat : un bouton « Bonjour » sous la rubrique « Modules », juste au-dessus de « Compte » ; son écran affiche le nom de la personne connectée.
Tests : `services/arpagona-api/tests/test_modules.py` (noyau) et `tests/ui/modules.test.cjs` (menu).

## Relais vers le service d'un module (proposition du 04/12/2026, à relire par Thibaud)

Proposition et code : Maël Cariou.

Un module qui a besoin d'un **service à lui** (état, calculs, fichiers) le déclare dans `module.json` :

| Champ | Valeur | Défaut |
|---|---|---|
| `service` | adresse locale du service : `http://127.0.0.1:<port>` (boucle locale seulement) | aucun : pas de relais |
| `public` | liste de préfixes relayés **sans session web** (ex. `["bras/"]`) ; le service vérifie alors son propre jeton | `[]` |
| `taille_max_mo` | taille maximale d'une requête relayée (fichiers), en Mo, 512 au plus | `64` |

Le noyau relaie `GET` et `POST` `/api/modules/<id>/<chemin>` vers `<service>/<chemin>` :
- avec la **session de la personne connectée** (sinon 401), et l'en-tête `X-Arpagona: 1` pour un `POST` ;
- il ajoute `X-Arpagona-Login`, `X-Arpagona-Nom`, `X-Arpagona-Role` (jamais pris du navigateur) et, si
  `ARPAGONA_MODULES_KEY_FILE` est réglé, `X-Arpagona-Module-Key` (secret partagé avec les services des modules) ;
- chaque `POST` réussi est écrit au **journal** (`module:<id>`) ;
- service arrêté : 503 ; module débranché ou chemin qui remonte (`..`) : 404.
Même modèle que `/api/kanban/` relayé vers `kanban-bridge`. Essais : `services/arpagona-api/tests/test_modules_relais.py`.
