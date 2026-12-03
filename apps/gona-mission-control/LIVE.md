# Mode vocal Live (GONA Mission Control)

Conversation vocale en direct avec l'agent Hermes de la session, depuis l'icône 📞 de la zone de saisie.
Le micro 🎙 (dictée) et la lecture 🔊 restent le mode standard, indépendants.

## Ce que fait le Live
- **Parole/silence** : détecteur d'énergie adaptatif dans le navigateur (bruit de fond suivi, hystérésis, pré-roulement).
- **Reconnaissance** : faster-whisper local (`small`, int8, français) dans un processus chaud (`live_worker.py`).
- **Agent** : le texte part dans la **même session Hermes** que le chat (`/api/chat` avec `live: true`). Mémoire, SOUL, outils,
  Hindsight : identiques au chat. Le tour reçoit seulement une consigne d'oral (phrases courtes, sans markdown).
- **Voix** : Piper local (`fr_FR-siwis-medium`), phrase par phrase au fil du flux SSE (`/api/stream`), lecture continue Web Audio.
- **Barge-in** : si l'utilisateur parle pendant que GONA parle, le son est coupé net, le tour moteur est arrêté
  (`/api/live/interrupt`) et la nouvelle phrase part. Pendant la réflexion (rien dit encore), la phrase rejoint le tour (steer).
- **Mémoire** : transcription et réponse sont écrites dans le fil et la session Hermes comme un message tapé.
- **États** : écoute · je t'entends · transcription · réflexion · parole (barre sous le fil).
- Pas d'écoute permanente : le micro n'est ouvert que pendant l'appel (Échap ou « Raccrocher » le coupe).

## Choix de transport (documenté à la demande)
WebRTC n'est pas utilisé en V1. Derrière Cloudflare Tunnel + Access il n'y a pas d'UDP entrant ; WebRTC aurait demandé un TURN
ou un fournisseur média. Comme VAD et annulation d'écho tournent dans le navigateur, seuls des **énoncés complets** montent
(WAV 16 kHz, ≈ 32 Ko/s de parole) en HTTPS, et la réponse descend en SSE + audio HTTPS. Même chemin que le chat : aucune
ouverture réseau, compatible web, appli Android (WebView) et kiosque iMac. Coût : 0 € (tout local).

## Routes
| Route | Rôle |
|---|---|
| `POST /api/live/stt` | WAV mono 16 kHz 16 bits (≤ 3 Mo) → `{text}` |
| `POST /api/live/tts` | `{text}` → WAV (Piper) |
| `POST /api/live/interrupt` | `{id}` → arrête le tour en cours (barge-in) |
| `POST /api/chat` | champ `live: true` : consigne d'oral pour ce tour |
| `GET /api/me` | `live: true` si le Live est disponible (l'icône 📞 n'apparaît que dans ce cas) |

## Exploitation
- Prérequis : `MC_VOICE_PYTHON` = interpréteur ayant `faster_whisper` et `piper` (même variable que la dictée) ; voix Piper dans
  `~/.hermes/profiles/gpt5/cache/piper-voices/` (`LIVE_PIPER_VOICE` pour en changer).
- Coupure : `GONA_MC_LIVE=0` (l'icône disparaît, routes en 404). Mémoire : le processus voix (~1 Go) s'arrête après 15 min sans appel.
- Casque conseillé : sur haut-parleur, le seuil de barge-in est doublé pour limiter l'écho résiduel.
- Android : l'appli doit autoriser la capture audio du WebView (`onPermissionRequest`, appli ≥ v0.13).
- Android ≥ v0.14 : micro natif en flux. Sur certains téléphones, `getUserMedia` du WebView échoue (`NotReadableError : Could not start audio source`).
  L'appli expose `AndroidLiveMic` (`start()` → `ok:SOURCE:aec|noaec` ou `error:NOM`, `stop()`) : `AudioRecord` 16 kHz mono PCM16, source
  VOICE_COMMUNICATION (annulation d'écho système) puis VOICE_RECOGNITION puis MIC, blocs de 80 ms poussés à `window.MCLiveMic.onPcm(base64)`
  (`onError(nom)`, `onStop('pause')` si l'appli passe en arrière-plan). `live.js` l'utilise s'il existe, sinon `getUserMedia` (3 essais, nom d'erreur affiché).
  VAD, barge-in et états sont inchangés (même `processFrame`). `AndroidMic` (dictée) reste séparé.

## Live « comme un appel » (appli Android ≥ v0.15)
Le Live se comporte comme le mode vocal de ChatGPT : écran d'appel, notification d'appel persistante, conversation qui continue en arrière-plan et écran verrouillé.
- **Écran d'appel** : dans l'appli (`window.AndroidLiveCall` présent), la barre Live prend tout l'écran : état, ce que GONA a entendu/dit, boutons **Couper le micro** et **Raccrocher**.
  Sur le web et l'iMac la barre reste en place ; le bouton « Couper le micro » y est aussi (voie B).
- **Service au premier plan** (`LiveCallService`, types `microphone|mediaPlayback`) : démarré par `AndroidLiveCall.begin()` quand le micro est ouvert, arrêté par `end()`.
  Il garde le processus en vie : le micro natif (AudioRecord) et le son de la page continuent appli en arrière-plan, autre appli au premier plan, écran éteint.
  Verrou CPU partiel + verrou Wi-Fi tant que l'appel dure ; mode audio `MODE_IN_COMMUNICATION` + focus audio vocal ; haut-parleur, ou casque filaire/USB/Bluetooth s'il est branché.
- **Notification d'appel** (`Notification.CallStyle`, Android 12+ ; boutons simples avant) : chronomètre, état (« Je t'écoute », « Je parle »…), **Raccrocher**, **Couper le micro**.
  Toucher la notification ramène à l'écran d'appel. Le texte du bouton Raccrocher est fourni par Android (langue du téléphone).
- **Raccrocher depuis la notification** : le micro natif est fermé tout de suite côté Java, la page reçoit `MCLive.stop()`, le service, la notification et le mode audio sont rendus.
- **Couper le micro** : la capture continue mais plus rien n'est envoyé à la page (coupure native), et la page n'analyse plus rien (`MCLive.mute(bool)`, `MCLive.muted()`).
- **Appel GSM entrant / autre appli qui prend l'audio** : perte transitoire du focus → micro en attente (« En attente »), repris à la fin ; perte définitive → fin d'appel.
- **Pas de ConnectionService** : l'intégration téléphone native (écran d'appel système, casque) demande un compte d'appel et la permission `MANAGE_OWN_CALLS`,
  sans gain pour une app sideload ; le focus audio + CallStyle donnent déjà l'essentiel. Repli si le service ne peut pas démarrer (permission micro absente) : Live au premier plan seulement, message à l'écran.
- **Voie A (Realtime ⚡)** : pas d'appel en arrière-plan (WebRTC dans la page) ; désactivée par défaut.
- Contrat page ↔ appli : `AndroidLiveCall.begin()` → `ok` | `error:NOM` · `end()` · `state(texte)` · `muted(bool)` · `active()` ; retour : `MCLive.stop(msg)`, `MCLive.mute(bool)`.
- Test : `tests/e2e/android_live_appel.mjs` (émulateur Android 15, banc isolé) : notification, service, arrière-plan, écran éteint, toucher la notification, micro coupé/rouvert, raccrocher.

## Tests
- `python3 -m unittest tests.test_live` : VAD, découpe en phrases, WAV, voix locale (faux processus), consigne d'oral, barge-in, HTTP.
- `tests/e2e/live_e2e.mjs` : vrai Chrome, micro simulé par fichier (`--use-file-for-fake-audio-capture`), mesure fin de parole → premier son
  et interruption (voir en-tête du fichier pour le banc).

## Banc de test (règle : jamais la session réelle de l'utilisateur)
- Profil Hermes jetable `live-bench` (clone sans Hindsight, mémoire coupée, modèle gpt-6.1-terra sur l'abonnement Codex, 0 €),
  servi par la passerelle sous `/p/live-bench`. MC de banc : `tests/e2e/sandbox_live_real.py 8761 8762` avec
  `BENCH_KEY_FILE=<clé du profil live-bench>` ; base MC neuve = conversation neuve = session Hermes neuve.
- Mesures du 02/12 (Chrome réel, micro simulé, voix locale chaude) : fin de parole → premier son 3,6 s à 6,7 s
  (VAD 0,75 · STT 0,7–1,4 · moteur → 1er texte 1,4–4,6 s · TTS 0,4–0,6). Le moteur domine ; le Live demande un raisonnement
  `low` (`LIVE_REASONING`) sauf réglage explicite. Barge-in : son coupé 2 → 0 sources, phrase suivante transcrite et jouée.
- Android : émulateur Android 15 (WebView de l'appli), `tests/e2e/android_live.mjs`, getUserMedia autorisé, 📞 visible, « Je t'écoute » + Raccrocher.
- Android micro natif (v0.14) : `tests/e2e/android_live_native.mjs` — parole injectée dans le micro virtuel de l'émulateur (`tests/e2e/android_inject_audio.py`, gRPC `injectAudio`),
  vérifie : écoute via AudioRecord, énoncé transcrit, réponse de l'agent du banc, libération du micro au raccroché et en arrière-plan. Variante de test de l'APK
  (cleartext `localhost` autorisé) ; l'APK livré est inchangé hormis cela.

## Live rapide (voie A, réglage ⚡, désactivé par défaut)
Voix Realtime d'OpenAI (WebRTC) payée par l'**abonnement** : le serveur utilise le jeton OAuth Codex de Hermes (`~/.hermes/auth.json`,
**lecture seule**, jamais rafraîchi ici). Jamais de clé API ni de moyen de paiement (`live_rt.py` ne lit aucune clé, un test le garde).
- **Réglage** : bouton ⚡ à côté de 📞 (visible si le serveur le propose). Enregistré côté serveur (`settings.live_fast`), absent = désactivé.
  Désactivé : aucun appel vers OpenAI. Coupure totale : `GONA_MC_LIVE_RT=0`.
- **Chemin** : le navigateur envoie son SDP à `POST /api/live/rt/offer` ; le serveur crée la clé éphémère (`/v1/realtime/client_secrets`, session
  figée côté serveur : consigne + outil `delegate_to_hermes`) puis relaie `/v1/realtime/calls`. Le navigateur ne voit aucun secret, la CSP ne change pas.
  Le média va directement navigateur ↔ OpenAI.
- **Outil `delegate_to_hermes`** : la demande (transcription exacte) part dans la **même session Hermes** (`/api/chat`, `live: true`) ; la réponse revient
  par le flux SSE et la voix Realtime la dit. Les échanges directs (bonjour, merci) sont écrits dans le fil (`POST /api/live/rt/transcript`) et rappelés
  à Hermes au tour suivant.
- **Repli automatique sur la voie B** : jeton absent/expiré, `insufficient_quota`, 401, 4xx/5xx à l'offre, erreur Realtime en cours d'appel, WebRTC
  coupé, ouverture > 12 s. Message lisible dans la barre d'état. Après quota/401, pause de 10 min côté serveur (pas de martèlement).
- **Facturation : NON PROUVÉE.** L'appel passe avec le jeton Codex, mais OpenAI ne documente pas qui paie (abonnement ou organisation Platform).
  À vérifier par Thibaud dans platform.openai.com → Usage (ligne `gpt-realtime`). Usage non documenté : peut cesser sans préavis → repli B.
- **Mesures** (banc live-bench, Chrome réel, micro simulé, 02/12) : A, fin de parole → 1er son (« Je regarde ») 0,75–0,86 s ; réponse Hermes dite 6,2–6,9 s
  (Hermes ≈ 4,6 s). B, fin de parole → 1er son 5,3–7,0 s. A change la *réactivité perçue* (accusé immédiat, bavardage direct) ; le temps de la réponse
  d'Hermes reste le facteur dominant dans les deux voies.
- **Tests** : `python3 -m unittest tests.test_live_rt` ; e2e `tests/e2e/live_rt_e2e.mjs <dossier> a|fallback` (banc isolé uniquement, voir plus haut).
