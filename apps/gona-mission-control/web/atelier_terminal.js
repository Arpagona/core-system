/* L'Atelier — terminal rétro « Codex CLI — Direct ».
   Suivi en lecture seule des événements publics d'un run Codex CLI local.
   Aucun shell, aucune commande : le serveur filtre par liste blanche et n'envoie
   que des genres connus (`session`, `tour`, `message`, `commande`, `outil`,
   `fichier`, `erreur`). Le client ne fait qu'afficher et redemander l'état. */
(function () {
  'use strict';
  const GENRES = {
    session: ['▶', 'g-tour'], tour: ['▶', 'g-tour'], message: ['»', 'g-msg'],
    commande: ['›', 'g-dim'], outil: ['·', 'g-dim'], fichier: ['✎', 'g-dim'],
    erreur: ['!', 'g-err'], fin: ['■', 'g-tour']
  };
  const MAX_LIGNES = 70;
  const DELAI_OUVERT = 1500, DELAI_REPLIE = 5000;

  const S = {
    root: null, tete: null, corps: null, lignes: null, mission: null, etatTxt: null,
    ouvert: false, curseur: 0, cle: null, etat: 'chargement', run: null,
    flux: null, demarre: false, transition: null, vide: null
  };

  const heure = iso => {
    if (!iso) return '·';
    const d = new Date(iso);
    return isNaN(d) ? '·' : d.toLocaleTimeString('fr-FR', { hour12: false });
  };

  function construire() {
    const root = document.createElement('div');
    root.id = 'codex-terminal';
    root.dataset.ouvert = '0';
    root.dataset.etat = 'chargement';

    const tete = document.createElement('button');
    tete.type = 'button';
    tete.className = 'ct-tete';
    tete.setAttribute('aria-expanded', 'false');
    tete.setAttribute('aria-controls', 'ct-log');
    tete.title = 'Codex CLI — Direct : cliquer pour replier ou agrandir';
    const led = document.createElement('span'); led.className = 'ct-led'; led.setAttribute('aria-hidden', 'true');
    const titre = document.createElement('span'); titre.className = 'ct-titre'; titre.textContent = 'Codex CLI — Direct';
    const etat = document.createElement('span'); etat.className = 'ct-etat'; etat.textContent = '…';
    const chev = document.createElement('span'); chev.className = 'ct-chev'; chev.setAttribute('aria-hidden', 'true'); chev.textContent = '▾';
    tete.append(led, titre, etat, chev);

    const corps = document.createElement('div');
    corps.className = 'ct-corps';
    corps.id = 'ct-log';
    corps.hidden = true;
    const mission = document.createElement('div'); mission.className = 'ct-mission';
    const lignes = document.createElement('ol'); lignes.className = 'ct-lignes'; lignes.setAttribute('aria-label', 'Événements publics du run Codex');
    lignes.setAttribute('aria-live', 'polite');
    const pied = document.createElement('div'); pied.className = 'ct-pied';
    pied.textContent = 'suivi automatique · lecture seule · aucun shell';
    corps.append(mission, lignes, pied);

    const trame = document.createElement('div'); trame.className = 'ct-trame'; trame.setAttribute('aria-hidden', 'true');
    root.append(trame, tete, corps);
    S.root = root; S.tete = tete; S.corps = corps; S.lignes = lignes; S.mission = mission; S.etatTxt = etat;
    tete.addEventListener('click', () => S.ouvert ? fermer() : ouvrir());
    corps.addEventListener('transitionend', () => { if (!S.ouvert) corps.hidden = true; });
  }

  function texteEtat() {
    if (S.etat === 'sansFlux') return 'ACTIF · FLUX INDISPONIBLE';
    if (S.etat === 'actif') {
      const r = S.run || {};
      return 'EN DIRECT' + (r.modele ? ' · ' + r.modele : '');
    }
    if (S.etat === 'fin') return 'TERMINÉ';
    if (S.etat === 'demo') return 'DÉMO · HORS LIGNE';
    if (S.etat === 'attente') return 'EN ATTENTE';
    if (S.etat === 'deconnecte') return 'RECONNEXION…';
    if (S.etat === 'refuse') return 'ACCÈS REFUSÉ';
    return '…';
  }

  function majEtat(etat) {
    S.etat = etat;
    S.root.dataset.etat = S.etat;
    S.etatTxt.textContent = texteEtat();
    majVide();
  }

  function majMission() {
    const r = S.run;
    let t = '';
    if (r && r.mission) t = r.mission.titre || ('carte ' + (r.mission.carte || ''));
    else if (r && r.carte) t = 'carte ' + r.carte;
    if (r && r.modele) t = (t ? t + ' · ' : '') + r.modele;
    S.mission.textContent = t ? 'mission · ' + t : '';
    S.mission.title = t || '';
  }

  function texteVide() {
    if (S.etat === 'sansFlux') return 'aucun événement accessible';
    if (S.etat === 'demo') return 'terminal désactivé en démo';
    if (S.etat === 'attente') return 'en attente d’un run Codex CLI…';
    if (S.etat === 'fin') return 'dernier run terminé — aucun run actif';
    if (S.etat === 'deconnecte') return 'serveur injoignable — nouvelle tentative…';
    if (S.etat === 'refuse') return 'terminal réservé à la session de Thibaud';
    return 'lecture des événements…';
  }

  function majVide() {
    if (!S.lignes) return;
    if (S.lignes.querySelectorAll('li:not(.ct-vide)').length === 0) {
      // Une seule ligne d'attente, conservée d'un sondage à l'autre (jamais recréée puis retirée).
      if (!S.vide) {
        S.vide = document.createElement('li');
        S.vide.className = 'ct-vide';
        S.lignes.append(S.vide);
      }
      S.vide.textContent = texteVide();
    } else if (S.vide) {
      S.vide.remove(); S.vide = null;
    }
  }

  function viderLignes() {
    S.lignes.replaceChildren();
    S.vide = null;
  }

  function ajouter(e) {
    if (!e || !GENRES[e.genre]) return;   // liste blanche aussi côté client
    if (S.vide) { S.vide.remove(); S.vide = null; }
    const li = document.createElement('li');
    li.className = GENRES[e.genre][1];
    const h = document.createElement('span'); h.className = 'ct-h'; h.textContent = heure(e.ts);
    const g = document.createElement('span'); g.className = 'ct-g'; g.textContent = GENRES[e.genre][0];
    const t = document.createElement('span'); t.className = 'ct-t'; t.textContent = String(e.texte || '');
    li.append(h, g, t);
    S.lignes.append(li);
    while (S.lignes.children.length > MAX_LIGNES) S.lignes.firstElementChild.remove();
    S.lignes.scrollTop = S.lignes.scrollHeight;
  }

  // Contrat commun avec Sunset. Une seule lecture en vol par vue, un seul
  // instantané pour le mur et le journal agrandi. Aucun stockage persistant.
  function suivre({board, afficher, delai = () => DELAI_OUVERT}) {
    let run = null, curseur = 0, lignes = [], echecs = 0;
    let requete = null, minuterie, arrete = false;
    const publier = etat => afficher({etat, run, curseur, lignes});
    function vider() {
      run = null;
      curseur = 0;
      if (lignes.length) lignes = [];
    }
    function appliquer(d) {
      if (d?.ok !== true || !['attente', 'actif', 'fin'].includes(d.etat) ||
          !Number.isSafeInteger(d.curseur) || d.curseur < 0 || !Array.isArray(d.evenements)) {
        throw Error('Instantané invalide');
      }
      const cle = d.run?.cle;
      if (d.etat === 'attente' || !cle || d.run.flux !== true) {
        vider();
        publier(d.etat === 'actif' ? 'sansFlux' : 'attente');
        return false;
      }
      if (typeof cle !== 'string' || (d.etat === 'fin' && !Number.isFinite(Date.parse(d.run.fin)))) {
        throw Error('Exécution invalide');
      }
      // Le serveur a filtré avec le curseur de A. Relire le début de B
      // même si B a déjà plus de lignes que A (curseur non décroissant).
      const reprendre = curseur > 0 && (cle !== run?.cle || d.curseur < curseur);
      if (reprendre || cle !== run?.cle) vider();
      run = d.run;
      if (reprendre) {
        publier(d.etat);
        return true;
      }
      const nouvelles = [];
      let dernier = curseur;
      for (const e of d.evenements) {
        if (e?.cle !== cle || !Number.isSafeInteger(e.id) || e.id <= dernier ||
            e.id > d.curseur || !Object.hasOwn(GENRES, e.genre) || typeof e.texte !== 'string') continue;
        nouvelles.push({id:e.id, genre:e.genre, texte:e.texte.slice(0, 200), ts:e.ts});
        dernier = e.id;
      }
      if (nouvelles.length) lignes = lignes.concat(nouvelles).slice(-MAX_LIGNES);
      curseur = d.curseur;
      publier(d.etat);
      return false;
    }
    function annuler() {
      clearTimeout(minuterie);
      requete?.abort();
      requete = null;
    }
    function programmer(ms) {
      clearTimeout(minuterie);
      if (!arrete && !document.hidden) minuterie = setTimeout(interroger, ms);
    }
    function panne() {
      echecs++;
      publier('deconnecte');
      programmer(Math.min(10000, 1500 * 2 ** echecs));
    }
    async function interroger() {
      if (arrete || requete || document.hidden) return;
      const courant = requete = new AbortController();
      // Invalider aussi une réponse dont json() se termine après abandon.
      clearTimeout(minuterie);
      minuterie = setTimeout(() => { annuler(); panne(); }, 8000);
      try {
        const u = new URL('/api/atelier/terminal', location.origin);
        u.searchParams.set('board', board);
        u.searchParams.set('curseur', String(curseur));
        const r = await fetch(u, {signal:courant.signal, credentials:'same-origin',
                                  mode:'same-origin', cache:'no-store', redirect:'manual'});
        if (requete !== courant) return;
        if ([401, 403].includes(r.status) || r.type === 'opaqueredirect') {
          vider();
          publier('refuse');
          programmer(DELAI_REPLIE);
          return;
        }
        if (!r.ok) throw Error('Terminal indisponible');
        const d = await r.json();
        if (requete !== courant) return;
        const reprise = appliquer(d);
        echecs = 0;
        programmer(reprise ? 0 : delai());
      } catch {
        if (requete === courant) panne();
      } finally {
        if (requete === courant) requete = null;
      }
    }
    function suspendre() { annuler(); vider(); publier('attente'); }
    function visibilite() { if (document.hidden) suspendre(); else interroger(); }
    function horsLigne() { annuler(); panne(); }
    const ecoute = new AbortController();
    const options = {signal:ecoute.signal};
    document.addEventListener('visibilitychange', visibilite, options);
    window.addEventListener('offline', horsLigne, options);
    window.addEventListener('online', interroger, options);
    window.addEventListener('pagehide', suspendre, options);
    window.addEventListener('pageshow', interroger, options);
    interroger();
    return {actualiser:interroger, arreter() {
      arrete = true; ecoute.abort(); suspendre();
    }};
  }

  function afficher({etat, run, curseur, lignes}) {
    const changement = S.journal !== lignes || S.etat !== etat;
    Object.assign(S, {run, curseur, cle:run?.cle || null, journal:lignes});
    if (changement) {
      viderLignes();
      for (const e of lignes) ajouter(e);
      if (etat === 'fin') ajouter({genre:'fin', ts:run.fin, texte:'run terminé'});
    }
    majMission();
    majEtat(etat);
  }

  function ouvrir() {
    if (!S.root) construire();
    S.ouvert = true;
    S.root.dataset.ouvert = '1';
    S.corps.hidden = false;
    requestAnimationFrame(() => { S.root.dataset.ouvert = '1'; });
    S.tete.setAttribute('aria-expanded', 'true');
    if (S.tete.scrollIntoView) S.tete.scrollIntoView({ block: 'nearest' });
    S.flux?.actualiser();
    return true;
  }

  function fermer() {
    S.ouvert = false;
    S.root.dataset.ouvert = '0';
    S.tete.setAttribute('aria-expanded', 'false');
    if (S.transition) clearTimeout(S.transition);
    S.transition = setTimeout(() => { if (!S.ouvert) S.corps.hidden = true; }, 220);
    return false;
  }

  function basculer() { return S.ouvert ? fermer() : ouvrir(); }

  function demarrer() {
    if (S.demarre) return;
    const scene = document.querySelector('#scene');
    if (!scene) return;
    if (!S.root) construire();
    scene.append(S.root);
    S.demarre = true;
    // L’Atelier classique peut changer de monde sans rechargement.
    const mode = document.getElementById('mode-reel');
    const tableau = document.getElementById('board');
    function synchroniser() {
      S.flux?.arreter();
      S.flux = null;
      if (mode?.getAttribute('aria-pressed') !== 'true') { majEtat('demo'); return; }
      majEtat('chargement');
      S.flux = suivre({board:tableau?.value || 'gona', afficher,
                      delai:() => S.ouvert ? DELAI_OUVERT : DELAI_REPLIE});
    }
    if (mode) new MutationObserver(synchroniser).observe(mode, {attributeFilter:['aria-pressed']});
    tableau?.addEventListener('change', synchroniser);
    synchroniser();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', demarrer);
  else demarrer();

  window.AtelierTerminal = {
    suivre, ouvrir, fermer, basculer,
    estOuvert: () => !!S.ouvert,
    etat: () => ({ ouvert: S.ouvert, etat: S.etat, curseur: S.curseur, cle: S.cle, run: S.run,
                   lignes: S.lignes ? S.lignes.children.length : 0 })
  };
})();
