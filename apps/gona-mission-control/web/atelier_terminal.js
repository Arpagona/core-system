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
  const DELAI_OUVERT = 1500, DELAI_REPLIE = 5000, DELAI_CACHE = 15000;

  const S = {
    root: null, tete: null, corps: null, lignes: null, mission: null, etatTxt: null,
    ouvert: false, curseur: 0, cle: null, etat: 'chargement', run: null, cleVue: null,
    minuterie: null, echecs: 0, enVol: false, demarre: false, transition: null, vide: null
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
    if (S.etat === 'actif') {
      const r = S.run || {};
      return 'EN DIRECT' + (r.modele ? ' · ' + r.modele : '');
    }
    if (S.etat === 'fin') return 'TERMINÉ';
    if (S.etat === 'attente') return 'EN ATTENTE';
    if (S.etat === 'deconnecte') return 'RECONNEXION…';
    if (S.etat === 'refuse') return 'ACCÈS REFUSÉ';
    return '…';
  }

  function majEtat(etat) {
    if (etat !== S.etat) {
      const avant = S.etat;
      S.etat = etat;
      if (etat === 'fin' && avant === 'actif' && S.cle === (S.run && S.run.cle)) {
        const r = S.run || {};
        ajouter({ genre: 'fin', ts: r.fin || new Date().toISOString(),
                  texte: 'run terminé' + (r.duree_s != null ? ' — durée ' + duree(r.duree_s) : '') });
      }
    }
    S.root.dataset.etat = S.etat;
    S.etatTxt.textContent = texteEtat();
    majVide();
  }

  function duree(s) {
    s = Math.max(0, Math.round(s || 0));
    const m = Math.floor(s / 60);
    return m ? m + ' min ' + (s % 60) + ' s' : s + ' s';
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

  function majVide() {
    if (!S.lignes) return;
    const doit = S.lignes.children.length === 0;
    if (doit && !S.vide) {
      S.vide = document.createElement('li');
      S.vide.className = 'ct-vide';
      S.vide.textContent = S.etat === 'attente' ? 'en attente d’un run Codex CLI…'
        : S.etat === 'deconnecte' ? 'serveur injoignable — nouvelle tentative…'
        : S.etat === 'refuse' ? 'terminal réservé à la session de Thibaud'
        : 'lecture des événements…';
      S.lignes.append(S.vide);
    } else if (!doit && S.vide) {
      S.vide.remove(); S.vide = null;
    } else if (S.vide) {
      S.vide.textContent = S.etat === 'attente' ? 'en attente d’un run Codex CLI…'
        : S.etat === 'deconnecte' ? 'serveur injoignable — nouvelle tentative…'
        : S.etat === 'refuse' ? 'terminal réservé à la session de Thibaud'
        : 'lecture des événements…';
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

  function appliquer(d) {
    if (!d || d.ok !== true) return;
    const cle = (d.run && d.run.cle) || null;
    if (S.cle !== null && cle !== S.cle) {
      // Nouveau run : on repart de zéro au prochain tour.
      S.cle = cle; S.curseur = 0; S.run = d.run || null;
      viderLignes();
    } else {
      S.cle = cle; S.run = d.run || null;
    }
    if (typeof d.curseur === 'number') {
      if (d.curseur < S.curseur) {   // serveur redémarré : curseur réinitialisé
        S.curseur = 0; viderLignes();
      } else {
        S.curseur = d.curseur;
      }
    }
    for (const e of (d.evenements || [])) ajouter(e);
    S.run = d.run || S.run;
    majMission();
    majEtat(d.etat || 'attente');
  }

  function programmer() {
    if (S.minuterie) clearTimeout(S.minuterie);
    let delai;
    if (S.echecs) delai = Math.min(10000, 1500 * Math.pow(2, S.echecs));
    else if (document.hidden) delai = DELAI_CACHE;
    else delai = S.ouvert ? DELAI_OUVERT : DELAI_REPLIE;
    S.minuterie = setTimeout(interroger, delai);
  }

  async function interroger() {
    if (S.enVol) return;
    S.enVol = true;
    try {
      const u = new URL('/api/atelier/terminal', location.origin);
      u.searchParams.set('curseur', String(S.curseur));
      const r = await fetch(u, { credentials: 'same-origin', cache: 'no-store' });
      if (r.status === 403) { S.echecs = 0; majEtat('refuse'); return; }
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const d = await r.json();
      S.echecs = 0;
      appliquer(d);
    } catch (e) {
      S.echecs += 1;
      majEtat('deconnecte');
    } finally {
      S.enVol = false;
      programmer();
    }
  }

  function ouvrir() {
    if (!S.root) construire();
    S.ouvert = true;
    S.root.dataset.ouvert = '1';
    S.corps.hidden = false;
    requestAnimationFrame(() => { S.root.dataset.ouvert = '1'; });
    S.tete.setAttribute('aria-expanded', 'true');
    if (S.tete.scrollIntoView) S.tete.scrollIntoView({ block: 'nearest' });
    if (S.demarre) { programmer(); interroger(); }
    return true;
  }

  function fermer() {
    S.ouvert = false;
    S.root.dataset.ouvert = '0';
    S.tete.setAttribute('aria-expanded', 'false');
    if (S.transition) clearTimeout(S.transition);
    S.transition = setTimeout(() => { if (!S.ouvert) S.corps.hidden = true; }, 220);
    programmer();
    return false;
  }

  function basculer() { return S.ouvert ? fermer() : ouvrir(); }

  function demarrer() {
    if (S.demarre) return;
    if (!S.root) construire();
    const scene = document.querySelector('#scene');
    if (!scene) return;
    scene.append(S.root);
    S.demarre = true;
    majEtat('chargement');
    interroger();
  }

  document.addEventListener('visibilitychange', () => { if (S.demarre) programmer(); });
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', demarrer);
  else demarrer();

  window.AtelierTerminal = {
    ouvrir, fermer, basculer,
    estOuvert: () => !!S.ouvert,
    etat: () => ({ ouvert: S.ouvert, etat: S.etat, curseur: S.curseur, cle: S.cle, run: S.run,
                   lignes: S.lignes ? S.lignes.children.length : 0 })
  };
})();
