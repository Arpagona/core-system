// Parcours réel de l'onglet Navigateur : GONA remplit, un second poste prend la main, GONA est bloquée, la main est rendue.
// BASE=http://127.0.0.1:8745 TOKEN=sandbox-token node tests/e2e/navigateur_e2e.mjs <dossier captures>
import { launch, newPage } from "./cdp.mjs";
const BASE = process.env.BASE, TOKEN = process.env.TOKEN, OUT = process.argv[2] || ".";
const SITE = process.env.SITE || "http://essai.test/";
const sleep = ms => new Promise(r => setTimeout(r, ms));
let ko = 0; const check = (n, ok, x = "") => { console.log((ok ? "ok   " : "ECHEC ") + n, x); if (!ok) ko++; };
const gona = async c => { const r = await fetch(BASE + "/api/navigateur/agent", { method: "POST", headers: { "X-MC-Token": TOKEN, "X-Gona": "1", "Content-Type": "application/json" }, body: JSON.stringify(c) }); return Object.assign(await r.json(), { http: r.status }); };
const ref = async nom => (await gona({ op: "lire" })).page.elements.find(e => e.nom === nom).ref;
async function jusqua(f, ms = 15000) { const t = Date.now(); while (Date.now() - t < ms) { const v = await f().catch(() => 0); if (v) return v; await sleep(60); } return false; }
const ouvrir = async p => {
  await p.goto(BASE + "/?t=" + TOKEN); await jusqua(() => p.eval(`!document.querySelector('.tab[data-view="navigateur"]').hidden`));
  await p.eval(`document.querySelector('.tab[data-view="navigateur"]').click()`);
  return jusqua(() => p.eval(`document.querySelector('.nav-toile')?.dataset.n > 0 && document.querySelector('.nav-attente').hidden`), 30000);
};
const etat = p => p.eval(`document.querySelector('.nav-etat').textContent`);
const main = p => p.eval(`document.querySelector('.nav-main').click()`);
const pixel = (p, x, y) => p.eval(`(()=>{const c=document.querySelector('.nav-toile');return [...c.getContext('2d').getImageData(Math.round(${x}*c.width),Math.round(${y}*c.height),1,1).data].slice(0,3).join()})()`);
// position du carré (rouge ou bleu) dans l'image, en coordonnées écran
const carre = p => p.eval(`(()=>{const c=document.querySelector('.nav-toile'),d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;let X=0,Y=0,n=0;for(let y=0;y<c.height;y+=4)for(let x=0;x<c.width;x+=4){const i=(y*c.width+x)*4;if((d[i]>200&&d[i+1]<90&&d[i+2]<90)||(d[i]<70&&d[i+1]<70&&d[i+2]>200)){X+=x;Y+=y;n++}}if(n<20)return null;const r=c.getBoundingClientRect();return {x:r.left+X/n/c.width*r.width,y:r.top+Y/n/c.height*r.height,rx:X/n/c.width,ry:Y/n/c.height}})()`);
const souris = (p, type, q, b = 1) => p.cmd("Input.dispatchMouseEvent", { type, x: q.x, y: q.y, button: "left", clickCount: 1, buttons: b });
const doigt = async (p, q) => { await p.cmd("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [q] }); await p.cmd("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] }); };

const b = await launch(9334), b2 = await launch(9335), b3 = await launch(9336);   // un Chrome par poste : un onglet caché coupe son flux
try {
  const poste1 = await newPage(b.port, { width: 1366, height: 860 });
  check("poste 1 : la page du navigateur s'affiche", await ouvrir(poste1));
  check("GONA ouvre la page d'essai", (await gona({ op: "ouvrir", url: SITE })).ok);
  await gona({ op: "message", texte: "Vérifie la ville puis rends-moi la main" });
  check("GONA remplit le nom", (await gona({ op: "remplir", ref: await ref("Nom"), texte: "Élodie Forêt" })).conforme);
  await sleep(400); check("état affiché : GONA", /GONA/.test(await etat(poste1)), await etat(poste1));
  await poste1.shot(OUT + "/bureau-gona.png");

  const poste2 = await newPage(b2.port, { width: 1280, height: 800 });
  check("poste 2 : même page, même onglet", await ouvrir(poste2) && /essai/.test(await poste2.eval(`document.querySelector('.nav-adresse').value`)));
  const r = await ref("Ville"); const longue = gona({ op: "remplir", ref: r, texte: "g".repeat(4000) });
  await sleep(500);
  const q = await jusqua(() => carre(poste2)); const t0 = Date.now();
  await souris(poste2, "mousePressed", q); await souris(poste2, "mouseReleased", q, 0);
  const fin = await longue; check("Thibaud clique : la saisie de GONA s'arrête", fin.http === 409 && fin.code === "main_thibaud", `${Date.now() - t0} ms`);
  check("GONA refusée ensuite", (await gona({ op: "cliquer", ref: r })).code === "main_thibaud" && (await gona({ op: "lire" })).code === "main_thibaud");
  await sleep(300); check("les deux postes l'affichent", /Thibaud/.test(await etat(poste1)) && /Thibaud/.test(await etat(poste2)), JSON.stringify([await etat(poste1), await etat(poste2), await poste1.eval(`document.hidden`)]));
  await poste2.shot(OUT + "/bureau-thibaud.png");

  const mesurer = async (p, geste) => {
    const c = await carre(p) || q; const L = [];
    for (let i = 0; i < 20; i++) {
      const d = await p.eval(`(()=>{const c=document.querySelector('.nav-toile'),g=c.getContext('2d'),px=()=>g.getImageData(Math.round(${c.rx}*c.width),Math.round(${c.ry}*c.height),1,1).data[0];window.__m=new Promise(ok=>c.addEventListener('pointerdown',()=>{const t=performance.now(),a=px();const f=()=>Math.abs(px()-a)>60?ok(performance.now()-t):performance.now()-t>4000?ok(-1):requestAnimationFrame(f);f()},{once:true}));return 1})()`);
      await geste(p, c); L.push(await p.eval(`window.__m`)); await sleep(120);
    }
    L.sort((a, b) => a - b); return { min: Math.round(L[0]), mediane: Math.round(L[10]), p95: Math.round(L[18]) };
  };
  const cliquer = async (p, c) => { await souris(p, "mousePressed", c); await souris(p, "mouseReleased", c, 0); };
  const m1 = await mesurer(poste2, cliquer); check("délai clic → image, bureau", m1.min > 0 && m1.p95 < 400, JSON.stringify(m1));

  await main(poste2); await sleep(300);
  check("main rendue", (await gona({ op: "etat" })).main === "gona");
  check("GONA doit relire", (await gona({ op: "cliquer", ref: r })).code === "relire");
  check("GONA termine", (await gona({ op: "remplir", ref: await ref("Ville"), texte: "Pau" })).conforme && (await gona({ op: "choisir", ref: await ref("Pays"), texte: "France" })).ok && (await gona({ op: "cliquer", ref: await ref("Valider") })).ok);
  await sleep(300); const tx = (await gona({ op: "lire" })).page.texte; check("formulaire validé", tx.includes("Merci Élodie Forêt de Pau, France"));
  await poste1.eval(`Navigateur.quitter()`); await poste2.eval(`Navigateur.quitter()`);

  const tel = await newPage(b3.port, { width: 390, height: 844, mobile: true });
  await tel.cmd("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 2 });
  check("téléphone : la page s'affiche", await ouvrir(tel)); await sleep(900);
  check("téléphone : page à la largeur de l'écran", await tel.eval(`(()=>{const c=document.querySelector('.nav-toile').getBoundingClientRect();return c.width<=390&&document.documentElement.scrollWidth<=390&&c.height>300})()`));
  const horsEcran = await tel.eval(`[...document.querySelectorAll('#nav-root button')].filter(b=>b.offsetParent&&!b.closest('.nav-onglets')&&(b.getBoundingClientRect().right>391||b.getBoundingClientRect().bottom>845)).map(b=>b.textContent).join()`);
  check("téléphone : toutes les commandes dans l'écran", !horsEcran, horsEcran);
  const h = await jusqua(() => carre(tel), 4000);
  const m2 = await mesurer(tel, doigt); check("délai toucher → image, téléphone", m2.min > 0 && m2.p95 < 400, JSON.stringify(m2));
  // champ Nom : premier champ de la page ; saisie d'accents par le champ invisible, puis défilement au doigt
  await gona({ op: "etat" }); await main(tel); await sleep(200); await gona({ op: "lire" }); await gona({ op: "cliquer", ref: await ref("Nom") }); await sleep(200);
  await tel.eval(`document.querySelector('.nav-saisie').focus()`); await tel.cmd("Input.insertText", { text: "é" }); await tel.cmd("Input.insertText", { text: "çŒ" });
  await sleep(500); check("téléphone : la frappe prend la main", /Thibaud/.test(await etat(tel))); await tel.shot(OUT + "/mobile-thibaud.png");
  await main(tel); await sleep(200); const nom = (await gona({ op: "lire" })).page.elements.find(e => e.nom === "Nom").valeur; check("téléphone : accents arrivés", nom.includes("éçŒ"), nom);
  const c1 = await carre(tel);
  await tel.cmd("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: 200, y: 600 }] }); for (let y = 590; y > 420; y -= 10) await tel.cmd("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x: 200, y }] }); await tel.cmd("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  await sleep(700); const c2 = await carre(tel); check("téléphone : défilement au doigt", c1 && (!c2 || c1.y - c2.y > 60), JSON.stringify([c1?.y, c2?.y]));
  await main(tel); await sleep(500); await tel.shot(OUT + "/mobile-gona.png");
  const refus = await fetch(BASE + "/api/navigateur/flux"); check("sans session : flux refusé", refus.status === 401);
} catch (e) { console.log("ECHEC exception", e); ko++; } finally { for (const x of [b, b2, b3]) x.close(); }
console.log(ko ? ko + " échec(s)" : "tout passe"); process.exit(ko ? 1 : 0);
