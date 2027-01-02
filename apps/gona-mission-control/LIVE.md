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

## Sortie audio de l'appel et niveau de la voix (appli Android ≥ v0.19, 18/12/2026)
Problème : voix « faible » même volume à fond, et aucune façon de passer à l'écouteur. Cause : le son du WebView sort en `USAGE_MEDIA`
(jamais vers l'écouteur, volume média) et Estelle sort à ≈ −19 dBFS RMS pour des crêtes à ≈ −8 dBFS (≈ 7 dB de marge inutilisée).
- **Bouton de sortie** `#live-route` (écran d'appel, appli seulement) : « 🔊 Haut-parleur » ⇄ « 📞 Écouteur ». `aria-pressed` = écouteur actif.
  L'état affiché est celui que l'appli **relit auprès d'Android** après chaque demande (`getCommunicationDevice`), jamais celui de la demande :
  refus (pas d'écouteur, casque branché) = état inchangé + message « Écouteur indisponible · … », aucun faux succès.
  Casque filaire/USB ou Bluetooth : le bouton est désactivé (« 🎧 Casque / Bluetooth »), le son suit le périphérique comme avant.
  Débranchement ou changement de périphérique : retour franc au haut-parleur (jamais d'écouteur par surprise).
  En mode écouteur : capteur de proximité (écran éteint contre l'oreille, évite les raccrochés par la joue). La notification d'appel a aussi l'action Écouteur/Haut-parleur.
- **Contrat page ↔ appli** : `AndroidLiveCall.route()` → JSON `{actif, mode: speaker|earpiece|bluetooth|wired, ecouteur, native, volume, raison}` ·
  `AndroidLiveCall.setEarpiece(bool)` → même JSON (état réel) · retour `window.MCLive.route(json)` à chaque changement.
  `AndroidLiveSpeaker` : `open(hz)` · `play(id, pcm16Base64)` · `stop()` (vide tout de suite : interruption volontaire) · `close()` · `diag()`; retour `window.MCLiveSpk.onEnd(id)`
  d'après la position de lecture réelle. La voix est jouée en `USAGE_VOICE_COMMUNICATION` : elle suit la sortie de communication choisie
  et sert de référence à l'annulation d'écho du micro. Seulement sur route haut-parleur/écouteur ; casque et Bluetooth gardent le son de la page.
  Si la lecture native échoue : repli sur le son de la page et écouteur désactivé (le routage ne serait pas fiable).
- **Niveau** (`shapeVoice`, `live.js`, appli seulement ; web et iMac inchangés) : coupe-bas 110 Hz, renfort de présence 2,8 kHz, mise au niveau cible
  sur les parties actives, limiteur doux (tanh) sous plafond. Profils : haut-parleur −13 dBFS RMS / crête ≤ −1 dBFS ; écouteur −22 dBFS / ≤ −8 dBFS (plafond dur natif 0,40) ;
  casque et Bluetooth −19 dBFS / ≤ −3 dBFS. Mesures Estelle réelle : +5,6 à +8,3 dB au haut-parleur, 0 échantillon écrêté, limiteur sur < 1 % des échantillons.
- **Volume système** : plus jamais forcé (v0.17 relevait média 60-80 % et appel 90 %). L'appli ne fait que **signaler** « Volume d'appel bas (NN %) »
  sous 40 %. Pendant l'appel, les touches de volume règlent le volume d'appel.
- Bancs : `tests/test_live.py` (niveaux, plafonds, profils, contrat) ; émulateur `tests/e2e/android_sortie_audio.mjs` (routage réel du service, lecteur natif
  `USAGE_VOICE_COMMUNICATION`, interruption, restauration, volumes intacts) et `android_sortie_simule.mjs` (logique de la page avec écouteur/refus/Bluetooth simulés) ;
  page de banc `sandbox_sortie.py`. L'émulateur n'a pas d'écouteur interne : le passage réel à l'écouteur ne se valide que sur un téléphone.

## Autorisations et attentes honnêtes (26/12/2026)

Constat : le 26/12 un tour a demandé l'autorisation d'écrire SOUL.md (fichier protégé). La demande n'a atteint aucune
surface (le prompt texte de la passerelle API échoue : `API server uses HTTP request/response, not send()`), le tour est
resté 1000 s en `waiting_for_approval`, et les quatre messages vocaux suivants (17:52, 17:55, 17:57, 18:00) sont restés
sans réponse audible jusqu'au timeout de 18:08.

- **Pont d'autorisation** (`backend_api.py`) : l'événement `approval.request` du flux Hermes crée un prompt (même contrat
  que `gateway_live._prompt` : `kind`, `prompt_id`, `description`, `command`, `choices`, `timeout_s`), publié en SSE
  (`{"type": "control", "prompt": …}`), conservé dans le snapshot (`prompts`), et résolu par `POST /api/control/respond`
  → `POST /v1/runs/{run_id}/approval` (choix `once`, `deny`, `session`, `always`).
- **Jamais bloquant** : sans réponse en `MC_APPROVAL_WAIT_S` (60 s par défaut), l'action est **refusée** (le silence n'est
  pas consentement ; aucune approbation automatique) et le tour continue. Un **nouveau message** pendant l'attente refuse
  aussi l'autorisation en attente pour libérer le fil tout de suite, puis suit son cours. Un barge-in (`/api/live/interrupt`)
  ou un `/stop` abandonne la demande.
- **Live (voie B)** : à la réception d'un `control`, la voix annonce « J'ai besoin de ton accord pour une action : … .
  Réponds dans le fil : Autoriser ou Refuser. » ; le carton du fil porte les boutons et le délai. Si le tour travaille
  encore, le Live dit la vérité : premier signal à 12 s (« Je travaille encore, je n'ai pas encore la réponse. » ou
  « J'attends ton accord dans le fil pour continuer. »), puis toutes les 45 s, cinq fois au plus. Ces phrases d'état ne
  comptent jamais comme la réponse du tour (pas de doublon de lecture).
- **Voix en échec** (synthèse ou décodage) : plus de silence — le texte reste affiché et un message visible dit
  « Voix indisponible · la réponse est écrite dans le fil ».
- **Live rapide (voie A)** : consigne renforcée (jamais d'action annoncée sans `delegate_to_hermes`) et garde côté client :
  une réponse sans outil qui promet une action (« Je viens de lancer la vérification, je te tiens au courant… ») n'entre
  pas dans le fil et est corrigée à voix haute, une fois par parole.
- **Tests** : `tests/test_approval_controls.py` (prompt visible, réponse transmise, refus sans réponse, nouveau message
  pendant l'attente = deux réponses, route HTTP et snapshot) ; `tests/test_live.py` (phrases d'état, voix en échec) ;
  `tests/test_live_rt.py` (`promiseClaim`, consigne). Cas rejoué : `tests/rejoue_approbation_26-12.py` (avant : fil bloqué, aucune surface ;
  après : prompt visible, choix transmis, tour répondu en 0,1 s).

## Messages rapprochés et arrêt d'un tour (26/12/2026 — cas des 23/12 et 21/12)

Deux séries plus anciennes n'avaient pas la cause du 26/12 (autorisation) :

- **23/12 12:42** — trois messages vocaux en 26 s. Les 2e et 3e rejoignent le tour en cours (`steer`). Hermes répond au
  1er message (266 car.) puis livre cette réponse par un `send()` que l'API server ne porte pas
  (`Queued-lane final send … failed: API server uses HTTP request/response, not send()`). La réponse intermédiaire
  était perdue ; seule la sortie finale du run (220 car.) revenait au backend, rattachée au 1er message, les deux
  messages suivants sans réponse propre. **Correctif (`backend_api.py`)** : quand un message a rejoint le tour, le texte
  déjà dit avant un outil est gardé, et chaque réponse retrouve le message qu'elle a répondu (`_split_answers`). Sans
  steer, rien ne change : la sortie finale reste la seule réponse du tour.
- **21/12 08:25** — un barge-in du Live arrête le tour pendant le rappel Hindsight (8 s, `api_calls=0`) ; Hermes rend
  « ⚠️ Your message was interrupted before processing started (likely by a recent /stop)… », que le fil affichait et
  lisait comme la réponse de GONA. **Correctif** : ce texte n'est jamais une réponse (`is_interrupt_notice`) ; le fil
  montre « Tour interrompu. ». **Live (`web/live.js`)** : un nouvel énoncé coupe le reste de la voix du tour précédent
  (`stopSpeech()` avant l'envoi) et la lecture audio ne repasse plus l'état « speaking » depuis « transcribing » :
  elle ne déclenche plus un faux barge-in qui arrêtait le tour qui venait de démarrer. Un vrai barge-in pendant la
  réponse reste inchangé (état « speaking » → `/api/live/interrupt`).
- **Tests** : `tests/test_live_echecs_anciens.py` (réponses réelles des 23/12 et 21/12 rejouées sur faux moteur, avis
  d'interruption en flux et en sortie, garde de `live.js`).
