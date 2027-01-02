/* Sunset HQ · TV Codex en lecture seule. ?tv=0 désactive le module.
   Le journal agrandi est modal : aucune écriture dans la caméra ou l’historique.
   Le flux partagé fournit des lignes expurgées et l’heure de leur observation
   par le serveur. L’amorce sans horodatage reste explicitement non datée. */
import './atelier_terminal.js';

const ETATS = {
  attente: ['En attente', '#ffbc70', 'Aucune exécution en direct'],
  actif: ['Direct', '#68f8cd', 'En attente du premier événement'],
  sansFlux: ['Sans flux', '#ffbc70', 'Exécution détectée · journal indisponible'],
  deconnecte: ['Déconnecté', '#ff988d', 'Connexion interrompue · nouvelle tentative…'],
  refuse: ['Accès refusé', '#ff988d', 'Journal réservé au propriétaire'],
  fin: ['Terminé', '#94ceff', 'Fin confirmée'],
  demo: ['Démo', '#ffbc70', 'Terminal réel désactivé']
};

function heure(ts) {
  return typeof ts === 'string' && Number.isFinite(Date.parse(ts))
    ? new Date(ts).toLocaleTimeString('fr-FR', {hour12:false}) : '—';
}

function creerEcran(T, scene) {
  const toile = document.createElement('canvas');
  toile.width = 1024;
  toile.height = 576;
  const g = toile.getContext('2d');
  const texture = new T.CanvasTexture(toile);
  texture.colorSpace = T.SRGBColorSpace;
  const support = new T.Group();
  support.name = 'sunset-tv';
  // Mur du fond, au-dessus de l’îlot droit, à l’écart du bureau de GONA.
  support.position.set(5.85, 4.9, -6.83);
  const cadre = new T.Mesh(new T.BoxGeometry(7.86, 4.5, .2),
    new T.MeshStandardMaterial({color:0x172231, roughness:.38, metalness:.65}));
  const dalle = new T.Mesh(new T.PlaneGeometry(7.68, 4.32),
    new T.MeshBasicMaterial({map:texture, toneMapped:false}));
  dalle.position.z = .105;
  support.add(cadre, dalle);
  scene.add(support);

  // La scène possède son renderer et sa caméra. Réutiliser la dernière paire
  // rend le retrait d’accès visible même quand l’animation est au repos.
  let renderer, camera;
  const precedent = scene.onAfterRender;
  function apres(r, s, c, ...suite) {
    precedent.call(this, r, s, c, ...suite);
    if (r.domElement.id === 'scene3d') { renderer = r; camera = c; }
  }
  scene.onAfterRender = apres;
  const rayon = new T.Raycaster();
  function touche(e) {
    if (!camera) return false;
    const r = renderer.domElement.getBoundingClientRect();
    rayon.setFromCamera({x:2*(e.clientX-r.left)/r.width-1, y:1-2*(e.clientY-r.top)/r.height}, camera);
    if (!rayon.intersectObject(dalle, false).length) return false;
    const opaques = [];
    scene.traverseVisible(o => { if (o.isMesh && !o.material.transparent) opaques.push(o); });
    return rayon.intersectObjects(opaques, false)[0]?.object === dalle;
  }
  function dessiner(etat, lignes, dernier) {
    const [titre, accent, vide] = ETATS[etat];
    g.fillStyle = '#091522';
    g.fillRect(0, 0, 1024, 576);
    function texte(t, x, y, taille, couleur, largeur) {
      g.font = 'bold ' + taille + 'px monospace';
      g.fillStyle = couleur;
      const mesure = g.measureText(t).width;
      if (mesure > largeur) {
        const lettres = Array.from(t);
        const n = Math.floor(lettres.length * largeur / mesure) - 1;
        t = lettres.slice(0, Math.max(0, n)).join('') + '…';
      }
      g.fillText(t, x, y, largeur);
    }
    texte('Codex CLI', 40, 103, 82, '#f4faff', 460);
    texte(titre, 524, 103, 63, accent, 475);
    g.fillStyle = accent;
    g.fillRect(40, 142, 944, 8);
    if (!lignes.length) texte(vide, 40, 298, 54, '#d6e5ec', 944);
    lignes.slice(-3).forEach((e, i) => {
      texte('› ' + e.texte, 40, 240+i*91, 64, e.genre === 'erreur' ? '#ffa397' : '#dcf8ff', 944);
    });
    texte(dernier === '—' ? 'Lecture seule' : 'Dernier événement  ' + dernier, 40, 530, 56, accent, 950);
    texture.needsUpdate = true;
    renderer?.render(scene, camera);
  }
  function retirer() {
    if (scene.onAfterRender === apres) scene.onAfterRender = precedent;
    scene.remove(support);
    for (const m of [cadre, dalle]) { m.geometry.dispose(); m.material.dispose(); }
    texture.dispose();
    renderer?.render(scene, camera);
  }
  return {dessiner, touche, retirer};
}

function element(tag, texte, parent) {
  const el = document.createElement(tag);
  if (tag === 'button') el.type = 'button';
  el.textContent = texte;
  parent?.append(el);
  return el;
}

export function installerTV({T, scene, ouvrirRef}) {
  const params = new URLSearchParams(location.search);
  const canvas = document.getElementById('scene3d');
  if (!canvas || params.get('tv') === '0') return;
  const demo = params.getAll('monde').includes('demo');
  const board = params.get('board') === 'default' ? 'default' : 'gona';
  const ecran = creerEcran(T, scene);
  const bouton = element('button', 'TV');
  bouton.id = 'sunset-tv';
  bouton.setAttribute('aria-haspopup', 'dialog');
  bouton.style.cssText = 'position:absolute;right:12px;bottom:12px;min-width:46px;min-height:44px;background:#102234;color:#a8ffed;border:1px solid #68f8cd';
  canvas.after(bouton);
  const vue = element('dialog', '', document.body);
  vue.id = 'sunset-tv-journal';
  vue.setAttribute('aria-label', 'Journal Codex CLI en lecture seule');
  vue.style.cssText = 'width:min(94vw,900px);max-height:94dvh;padding:clamp(12px,3vw,26px);background:#091522;color:#edfaff;border:1px solid #49718a;border-radius:18px;box-shadow:0 12px 64px #010811af';
  const haut = element('div', '', vue);
  haut.style.cssText = 'display:flex;align-items:center;gap:12px;flex-wrap:wrap';
  const retour = element('button', '← Retour', haut);
  element('strong', 'Codex CLI', haut).style.color = '#edfaff';
  const statut = element('span', '', haut);
  statut.setAttribute('aria-live', 'polite');
  const date = element('p', '', vue);
  date.style.cssText = 'font-size:14px;color:#bed3e4;margin:10px 0';
  const journal = element('ol', '', vue);
  journal.tabIndex = 0;
  journal.setAttribute('aria-label', 'Événements publics');
  journal.style.cssText = 'list-style:none;padding:0;margin:0 0 10px;overflow:auto;overscroll-behavior:contain;max-height:min(56dvh,calc(90dvh - 190px));font:15px/1.6 monospace;overflow-wrap:anywhere';
  const dossier = element('button', 'Ouvrir le dossier', vue);
  let ref = null, precedent, focus, flux;
  function afficher({etat, run, lignes}) {
    const m = run?.mission;
    ref = typeof ouvrirRef === 'function' && ['actif', 'fin'].includes(etat) &&
      m?.board === board && m.carte === run.carte && /^t_[a-zA-Z0-9_-]+$/.test(run.carte) &&
      run.ref === board + '/' + run.carte ? run.ref : null;
    dossier.hidden = !ref;
    if (!ref && document.activeElement === dossier) retour.focus();
    if (precedent?.lignes === lignes && precedent.etat === etat) return;
    const [libelle, accent, vide] = ETATS[etat];
    const dernier = heure(lignes.at(-1)?.ts);
    bouton.title = 'Agrandir la TV Codex CLI · ' + libelle;
    bouton.setAttribute('aria-label', bouton.title);
    statut.textContent = libelle;
    statut.style.color = accent;
    date.textContent = 'Lecture seule' + (dernier !== '—' ? ' · Dernier événement observé à ' + dernier
      : lignes.length ? ' · Heure du dernier événement inconnue' : '');
    const suivre = precedent?.cle !== run?.cle || journal.scrollHeight - journal.scrollTop - journal.clientHeight < 12;
    const position = journal.scrollTop;
    journal.replaceChildren();
    if (!lignes.length || etat === 'deconnecte') element('li', vide, journal);
    for (const e of lignes) {
      const li = element('li', '', journal);
      li.style.cssText = 'border-top:1px solid #233b50;padding:7px 0';
      element('span', heure(e.ts) + '  ', li).style.color = '#84d8e6';
      element('span', e.texte, li).style.color = e.genre === 'erreur' ? '#ffa397' : '#edfaff';
    }
    journal.scrollTop = suivre ? journal.scrollHeight : position;
    precedent = {lignes, etat, cle:run?.cle};
    ecran.dessiner(etat, lignes, dernier);
  }

  function ouvrir() {
    if (vue.open) return;
    focus = document.activeElement;
    vue.showModal();
    retour.focus();
    journal.scrollTop = journal.scrollHeight;
    flux?.actualiser();
  }
  function fermer() {
    if (!vue.open) return;
    vue.close();
    if (focus?.isConnected) focus.focus({preventScroll:true});
  }
  bouton.onclick = ouvrir;
  retour.onclick = fermer;
  dossier.onclick = () => {
    if (!ref) return;
    fermer();
    ouvrirRef(ref);
  };
  const ecoute = new AbortController();
  const capture = {capture:true, signal:ecoute.signal};
  window.addEventListener('keydown', e => {
    if (vue.open && e.key === 'Escape') {
      e.preventDefault();
      e.stopImmediatePropagation();
      fermer();
    }
  }, capture);
  // L’hôte sélectionne dès pointerup. Une annulation libère son suivi du
  // doigt uniquement pour un appui sur la dalle, jamais sur glissé ou pincement.
  let appui;
  canvas.addEventListener('pointerdown', e => {
    appui = e.isPrimary && e.button === 0 && ecran.touche(e) ? e : null;
  }, capture);
  canvas.addEventListener('pointermove', e => {
    if (appui && Math.hypot(e.clientX-appui.clientX, e.clientY-appui.clientY) > 5) appui = null;
  }, capture);
  canvas.addEventListener('pointercancel', () => { appui = null; }, capture);
  canvas.addEventListener('pointerup', e => {
    const origine = appui;
    appui = null;
    if (origine?.pointerId !== e.pointerId || !ecran.touche(e)) return;
    e.stopImmediatePropagation();
    canvas.dispatchEvent(new PointerEvent('pointercancel', {pointerId:e.pointerId}));
    ouvrir();
  }, capture);

  afficher({etat:demo ? 'demo' : 'attente', lignes:[]});
  if (!demo) flux = window.AtelierTerminal.suivre({board, afficher});
  return {ouvrir, fermer, detruire() {
    fermer();
    ecoute.abort();
    flux?.arreter();
    bouton.remove();
    vue.remove();
    ecran.retirer();
  }};
}
