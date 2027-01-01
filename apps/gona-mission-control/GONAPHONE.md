# GONA Phone — téléphone Android dédié, accès privé (v1, 01/01/2027)

GONA Phone est l'émulateur Android **dédié** installé sur le Ryzen : un AVD indépendant (`GONA_Phone`, série
`emulator-5580`, image officielle Google Play `android-35;google_apis_playstore;x86_64`) qui sert de téléphone
pour les applis du Play Store (Courses U). Ce module de Mission Control n'ouvre qu'un accès **privé** à son
écran : voir, appuyer, glisser, trois touches système. Rien d'autre.

## Ce qui est permis

| Action | Ce que fait le serveur |
|---|---|
| Voir l'écran | `GET /api/gonaphone/ecran?session=…` → `adb -s <série> exec-out screencap -p`, PNG renvoyé au propriétaire, jamais écrit ni journalisé |
| Appuyer / glisser | `POST /api/gonaphone/tactile` `{action: tap, x, y}` ou `{action: swipe, x, y, x2, y2, ms}` → `adb -s <série> shell input tap|swipe …` |
| Touches système | `POST /api/gonaphone/touche` `{touche: retour|accueil|recentes}` → `keyevent 4|3|187` |
| Prendre / libérer | `POST /api/gonaphone/prendre` · `/liberer` — prise en main exclusive |
| État | `GET /api/gonaphone/etat` — appareil présent, taille d'écran, prise en cours |

## Ce qui est refusé par construction

- **Aucun shell générique** : pas de route qui transmette une commande ; le numéro de série vient de la
  configuration (`GONA_MC_GONAPHONE_SERIE`), jamais du réseau ; coordonnées entières bornées à la taille d'écran.
- **Aucune saisie de texte à distance** : ni `input text`, ni clavier, ni collage. Un mot de passe, un code ou
  une recherche se tapent dans la **fenêtre native** de l'émulateur sur le bureau du Ryzen.
- **Aucune capture conservée** : la capture est renvoyée en mémoire, sans écriture disque, sans journal.
- **Propriétaire seulement** : anonyme → 401 ; jeton de service (`X-MC-Token`, agent) → 403 ; compte Access ou
  pont autre que le propriétaire → 403 ; module non configuré → 404. Jamais l'équipe, jamais Telegram.
- **Anti-CSRF** : `X-Gona: 1` obligatoire, `Origin` du même hôte et `Sec-Fetch-Site: same-origin` exigés en POST.
- **Prise en main exclusive** : un seul identifiant d'onglet (`X-Gona-Session`) tient l'appareil ; une autre
  session reçoit 409 « Prise en main par une autre session (encore N s) ». La prise expire après
  `GONA_MC_GONAPHONE_TTL` secondes sans requête (défaut 60 s). Quitter l'onglet de Mission Control libère la prise.

## Page privée

`/gonaphone` — page sombre autonome (CSP `frame-ancestors 'self'`, aucune ressource externe) : image de l'écran
réelle, appui au doigt ou à la souris, glissement, boutons Retour / Accueil / Récentes, boutons Prendre en main
et Libérer. Elle s'ouvre aussi dans l'onglet **GONA Phone** de Mission Control (iframe même origine, chargée à
la première ouverture), visible seulement quand `/api/me` répond `gonaphone: true`.

## Activation (Ryzen uniquement)

Drop-in `arpagona-mission-control-alpha.service.d/gonaphone.conf` :

    [Service]
    Environment=GONA_MC_GONAPHONE=1
    Environment=GONA_MC_GONAPHONE_OWNERS=thibaud,contact@arpagona.com
    Environment=GONA_MC_GONAPHONE_SERIE=emulator-5580

Variables : `GONA_MC_GONAPHONE` (1 = module présent), `GONA_MC_GONAPHONE_OWNERS`, `GONA_MC_GONAPHONE_SERIE`,
`GONA_MC_GONAPHONE_TTL` (secondes), `GONA_MC_ADB` (chemin d'adb, défaut `~/Android/Sdk/platform-tools/adb`).
Sans `GONA_MC_GONAPHONE=1` : 404 partout (cas d'Atlas, où la fonction reste coupée).

## Émulateur (hors dépôt)

Unité utilisateur `gona-phone.service` sur le Ryzen : `emulator -avd GONA_Phone -port 5580 -no-boot-anim
-no-snapshot -gpu swiftshader_indirect -no-audio`, fenêtre sur `DISPLAY=:0`. Série stable `emulator-5580`.
L'AVD garde ses données (`userdata`) d'un redémarrage à l'autre : connexion Play Store et applis installées
survivent à `adb reboot` comme à un arrêt/relance du service.

## Tests

`python3 -m unittest tests.test_gonaphone` (36 contrôles) : bornes, série fixe, aucune opération de texte ou de
shell, prise exclusive entre deux sessions, expiration, refus anonyme / agent / autre compte / module coupé,
anti-CSRF, page privée, aucune capture écrite sur disque.
