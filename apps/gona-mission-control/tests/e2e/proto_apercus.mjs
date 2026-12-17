// Génère les aperçus avant/après de l'essai d'interface (web/proto-img/<élément>-avant|apres.png).
// Banc isolé : python3 sandbox_proto.py 8741 8742 ; données SYNTHÉTIQUES uniquement. Chaque « après » n'active QUE son élément
// (preuve d'indépendance). Usage : node proto_apercus.mjs <dossier de sortie>   env GONA (8741) CTL (8742)
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8741", CTL = process.env.CTL || "http://127.0.0.1:8742";
const LONG = "**Conclusion.** On garde la configuration actuelle. Rien n'est signé.\n\n" + Array.from({ length: 24 }, (_, i) => `## Point ${i + 1}\n\nTexte synthétique de démonstration numéro ${i + 1}, assez long pour faire défiler la fiche.\n`).join("\n");
try { await fetch(CTL, { method: "POST", body: JSON.stringify({ op: "card", id: "t_a0000001", title: "Rapport long synthétique", body: "Brief", result: LONG }) }); } catch {}
await sleep(6500);
const b = await launch(9395);
const setPx = (p, tokens) => p.eval(`(()=>{const h=document.documentElement; ${tokens.length ? `h.setAttribute('data-px',${JSON.stringify(tokens.join(" "))})` : `h.removeAttribute('data-px')`}})()`);
const clip = (p, path, x, y, w, h, scale = 1) => p.cmd("Page.captureScreenshot", { format: "png", clip: { x, y, width: w, height: h, scale } }).then(async r => { (await import("node:fs")).writeFileSync(path, Buffer.from(r.data, "base64")); console.log("capture", path); });
const desktop = await newPage(b.port, { width: 1440, height: 900 });
await desktop.goto(BASE + "/?t=sandbox-token", 3000);
await desktop.eval(`document.querySelectorAll('#nav .tab[hidden]').forEach(t=>t.hidden=false)`);   // montre la liste complète (banc)
await sleep(500);
// MENU : le haut de la colonne latérale
await setPx(desktop, []); await sleep(200); await clip(desktop, `${OUT}/menu-avant.png`, 24, 14, 300, 540);
await setPx(desktop, ["menu"]); await sleep(300); await clip(desktop, `${OUT}/menu-apres.png`, 24, 14, 300, 540);
// COULEUR / RELIEF : Comptes rendus
await desktop.eval(`document.querySelector('.tab[data-view="reports"]').click()`); await sleep(500);
await desktop.eval(`document.querySelector('#reports-filters [data-kind="kanban"]')&&document.querySelector('#reports-filters [data-kind="kanban"]').click()`); await sleep(1500);
await setPx(desktop, []); await sleep(200); await clip(desktop, `${OUT}/couleur-avant.png`, 20, 14, 800, 500);
await setPx(desktop, ["couleur"]); await sleep(300); await clip(desktop, `${OUT}/couleur-apres.png`, 20, 14, 800, 500);
await setPx(desktop, ["relief"]); await sleep(300); await clip(desktop, `${OUT}/relief-apres.png`, 270, 190, 640, 400);
await setPx(desktop, []); await sleep(200); await clip(desktop, `${OUT}/relief-avant.png`, 270, 190, 640, 400);
// FERMER (téléphone, fiche longue défilée en bas) et MOUVEMENT (fiche au début de l'animation)
const mob = await newPage(b.port, { width: 390, height: 844, mobile: true });
await mob.goto(BASE + "/?t=sandbox-token", 3000);
const ouvrir = async () => {
  await mob.eval(`document.getElementById("nav-toggle").click()`); await mob.eval(`document.querySelector('.tab[data-view="reports"]').click()`); await sleep(700);
  await mob.eval(`document.querySelector('#reports-filters [data-kind="kanban"]')&&document.querySelector('#reports-filters [data-kind="kanban"]').click()`); await sleep(1500);
  await mob.eval(`(()=>{const c=[...document.querySelectorAll('#reports-list .report')].find(e=>/Rapport long/.test(e.textContent)); const b=c&&c.querySelector('.report-cta'); b&&b.click()})()`); await sleep(900);
};
await setPx(mob, []); await ouvrir();
await mob.eval(`(()=>{const d=document.getElementById('card-dialog'); d.scrollTop=d.scrollHeight})()`); await sleep(400);
await clip(mob, `${OUT}/fermer-avant.png`, 0, 0, 390, 244, 1.64);
await mob.eval(`document.getElementById('card-dialog').close()`);
await setPx(mob, ["fermer"]);
await mob.eval(`document.getElementById('card-dialog').showModal(); document.getElementById('card-dialog').scrollTop=document.getElementById('card-dialog').scrollHeight`); await sleep(500);
await clip(mob, `${OUT}/fermer-apres.png`, 0, 0, 390, 244, 1.64);
await mob.eval(`document.getElementById('card-dialog').close()`);
// mouvement : fiche ouverte (avant : déjà posée) / début de l'entrée (après : figée à 70 ms)
await setPx(mob, []);
await mob.eval(`document.getElementById('card-dialog').showModal(); document.getElementById('card-dialog').scrollTop=0`); await sleep(500);
await clip(mob, `${OUT}/mouvement-avant.png`, 0, 0, 390, 244, 1.64);
await mob.eval(`document.getElementById('card-dialog').close()`);
await setPx(mob, ["mouvement"]);
await mob.eval(`(()=>{const d=document.getElementById('card-dialog'); d.showModal(); d.scrollTop=0; d.getAnimations({subtree:false}).concat(document.getAnimations()).forEach(a=>{a.pause(); a.currentTime=70;})})()`); await sleep(150);
await clip(mob, `${OUT}/mouvement-apres.png`, 0, 0, 390, 244, 1.64);
b.close(); process.exit(0);
