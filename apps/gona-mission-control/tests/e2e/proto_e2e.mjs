// Essai d'interface réversible : recette navigateur (banc isolé sandbox_proto.py, données SYNTHÉTIQUES, aucune donnée réelle).
// Usage : node proto_e2e.mjs <dossier captures> ; env GONA (8741) CTL (8742) ; VP=desktop|mobile ; CDP_INSECURE=1 si HTTPS local.
// Vérifie : ancienne interface intacte, indépendance des cinq éléments, croix après défilement, menu complet, bascule + persistance,
// retour immédiat, choix dans À toi, mouvement réduit, contrastes, bandeau blanc.
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8741", CTL = process.env.CTL || "http://127.0.0.1:8742";
const TOKEN = process.env.TOKEN || "sandbox-token";
const name = process.env.VP || "desktop";
const vp = name === "mobile" ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 };
const EL = ["menu", "fermer", "couleur", "mouvement", "relief"];
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + name + " : " + k + (x ? " · " + x : "")); if (!ok) fails++; };
const LONG = "**Conclusion.** On garde la configuration actuelle. Rien n'est signé.\n\n" + Array.from({ length: 30 }, (_, i) => `## Point ${i + 1}\n\nTexte synthétique numéro ${i + 1}, assez long pour faire défiler la fiche et vérifier que la croix reste visible en bas de page.\n`).join("\n") + "\nFIN-DU-RAPPORT";
try { await fetch(CTL, { method: "POST", body: JSON.stringify({ op: "card", id: "t_a0000001", title: "Rapport long synthétique", body: "Brief", result: LONG }) }); } catch {}
await sleep(6500);
const b = await launch(Number(process.env.CDP_PORT || 9397));
const p = await newPage(b.port, vp);
const api = (path, body) => p.eval(`fetch(${JSON.stringify(path)},{method:${body ? '"POST"' : '"GET"'},credentials:"same-origin",headers:{"Content-Type":"application/json","X-Gona":"1"}${body ? `,body:${JSON.stringify(JSON.stringify(body))}` : ""}}).then(r=>r.json())`);
const attr = () => p.eval(`document.documentElement.getAttribute("data-px")`);
const setPx = tokens => p.eval(`(()=>{const h=document.documentElement; ${"tokens".length ? "" : ""} const t=${JSON.stringify(tokens)}; if(t.length) h.setAttribute("data-px",t.join(" ")); else h.removeAttribute("data-px");})()`);
const openView = async v => { if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`); await p.eval(`document.querySelector('#nav .tab[data-view="${v}"]').click()`); await sleep(500); };
const closeAll = () => p.eval(`document.querySelectorAll("dialog[open]").forEach(d=>d.close())`);

try {
  // ---------- 0. départ : l'état serveur est remis à zéro (banc neuf), cookie du propriétaire posé par ?t= ----------
  await p.goto(BASE + `/?t=${TOKEN}`, 3000);
  await p.eval(`document.querySelectorAll('#nav .tab[hidden]').forEach(t=>t.hidden=false)`);   // le banc n'active pas Compta, Candidatures… : on les montre pour tester la liste complète
  const me = await api("/api/me");
  check("propriétaire reconnu (/api/me proto)", me.proto === true);
  await api("/api/proto", { on: Object.fromEntries(EL.map(k => [k, true])), verdict: Object.fromEntries(EL.map(k => [k, "essai"])), source: "e2e" });
  await p.goto(BASE + "/", 2500);
  await p.eval(`document.querySelectorAll('#nav .tab[hidden]').forEach(t=>t.hidden=false)`);
  check("essai complet appliqué par défaut au propriétaire", (await attr() || "").split(" ").sort().join() === [...EL].sort().join(), String(await attr()));

  // ---------- 1. ancienne interface intacte : styles calculés identiques proto.css actif/inactif ----------
  const snap = `(()=>{const sel=["body","header.bar","header.bar .btn","#nav",'#nav .tab:not(.px-gt)',".workspace",".panel",".btn",".card","dialog","h2",".eyebrow",".badge","textarea","input"];const skip=new Set(["height","block-size","perspective-origin","transform-origin","width","inline-size"]);const out={};for(const s of sel){const els=[...document.querySelectorAll(s)].filter(e=>!e.className||!/(^| )px-/.test(String(e.className))).slice(0,12);out[s]=els.map(e=>{const cs=getComputedStyle(e);const o={};for(const k of cs){if(skip.has(k)||k.startsWith("--px")||k==="grid-template-rows")continue;o[k]=cs.getPropertyValue(k)}return o})}return JSON.stringify(out)})()`;
  const diff = async view => {
    await openView(view); await closeAll();
    await setPx([]); await sleep(300); const off = await p.eval(snap);
    await p.eval(`[...document.styleSheets].forEach(s=>{if(/proto\\.css/.test(s.href))s.disabled=true})`); await sleep(300); const raw = await p.eval(snap);
    await p.eval(`[...document.styleSheets].forEach(s=>{if(/proto\\.css/.test(s.href))s.disabled=false})`);
    const A = JSON.parse(off), B = JSON.parse(raw); let n = 0; const ex = [];
    for (const s of Object.keys(A)) for (let i = 0; i < (A[s] || []).length; i++) for (const k of Object.keys(A[s][i])) if (A[s][i][k] !== (B[s][i] || {})[k]) { n++; if (ex.length < 3) ex.push(`${s}[${i}].${k}: ${A[s][i][k]} ≠ ${(B[s][i] || {})[k]}`); }
    check(`ancienne interface intacte sans jeton (${view}) : 0 écart de style calculé`, n === 0, ex.join(" | "));
  };
  await diff("chat"); await diff("reports");
  await setPx(EL);

  // ---------- 2. indépendance : chaque jeton seul ----------
  await openView("reports");
  await p.eval(`document.querySelector('#reports-filters [data-kind="kanban"]')&&document.querySelector('#reports-filters [data-kind="kanban"]').click()`); await sleep(1500);
  await p.eval(`(()=>{const c=[...document.querySelectorAll('#reports-list .report')].find(e=>/Rapport long/.test(e.textContent)); const b=c&&c.querySelector('.report-cta'); b&&b.click()})()`); await sleep(1000);
  check("fiche longue ouverte", await p.eval(`document.getElementById("card-dialog").open`));
  const indic = `(()=>{const d=document.getElementById("card-dialog");const x=d.querySelector(":scope>.px-x");const gt=document.querySelector(".px-gt");const panel=document.querySelector(".workspace>.panel:not([hidden])")||document.querySelector(".workspace>section:not([hidden])");const btn=document.querySelector("#reports-more, .btn");
    return JSON.stringify({menu:!!gt&&getComputedStyle(gt).display!=="none",
      fermer:!!x&&getComputedStyle(x).display!=="none",
      couleur:getComputedStyle(panel).borderTopWidth==="3px"&&getComputedStyle(panel).borderTopColor!=="rgba(0, 0, 0, 0)"&&getComputedStyle(d).borderTopWidth==="3px",
      mouvement:getComputedStyle(d).animationName.includes("px-dlg")||getComputedStyle(d).animationName.includes("px-sheet"),
      relief:getComputedStyle(d).boxShadow!=="none"&&getComputedStyle(d).boxShadow.includes("inset")})})()`;
  const noMove = `(()=>{const d=document.getElementById("card-dialog");d.getAnimations().forEach(a=>a.finish())})()`;
  for (const only of EL) {
    await setPx([only]); await p.eval(`document.getElementById("card-dialog").close();document.getElementById("card-dialog").showModal()`); await sleep(350);
    const I = JSON.parse(await p.eval(indic));
    const ok = EL.every(k => I[k] === (k === only));
    check(`jeton « ${only} » seul : seul son effet est visible`, ok, JSON.stringify(I));
  }
  await setPx([]); await p.eval(`document.getElementById("card-dialog").close();document.getElementById("card-dialog").showModal()`); await sleep(300);
  { const I0 = JSON.parse(await p.eval(indic)); check("aucun jeton : aucun effet visible", EL.every(k => I0[k] === false), JSON.stringify(I0)); }
  await setPx(EL); await closeAll();

  // ---------- 3. croix après défilement, dans chaque fenêtre ----------
  const croix = async (label, openFn) => {
    await closeAll(); await openFn(); await sleep(500);
    const R = await p.eval(`(()=>{const d=[...document.querySelectorAll("dialog[open]")].pop(); if(!d) return null; d.scrollTop=d.scrollHeight; return new Promise(r=>setTimeout(()=>{const x=d.querySelector(":scope>.px-x"); const xr=x&&x.getBoundingClientRect(), dr=d.getBoundingClientRect(); const vis=!!x&&xr.width>0&&xr.top>=dr.top-1&&xr.bottom<=dr.bottom+1&&xr.left>=dr.left-1&&xr.right<=dr.right+1&&xr.top>=0&&xr.right<=innerWidth; const top=document.elementFromPoint(xr.left+xr.width/2,xr.top+xr.height/2);
      r({id:d.id||d.className,scrolled:d.scrollTop,max:d.scrollHeight-d.clientHeight,w:xr&&xr.width,h:xr&&xr.height,vis,onTop:!!top&&(top===x||x.contains(top)),dist:xr&&Math.round(xr.top-dr.top)})},400))})()`);
    check(`${label} : croix visible, tactile (≥ 44 px), au premier plan, après défilement`, !!R && R.vis && R.w >= 44 && R.h >= 44 && R.onTop && (R.max === 0 || R.scrolled > 0), JSON.stringify(R));
    if (R) await p.shot(`${OUT}/${name}-croix-${label.replace(/\W+/g, "-")}.png`);
    await p.eval(`(()=>{const d=[...document.querySelectorAll("dialog[open]")].pop(); d.querySelector(":scope>.px-x").click()})()`); await sleep(200);
    check(`${label} : un appui sur la croix ferme la fenêtre`, await p.eval(`document.querySelectorAll("dialog[open]").length===0`));
  };
  await croix("compte rendu long", () => p.eval(`document.getElementById("card-dialog").showModal()`));
  await croix("nouvelle carte", () => p.eval(`document.getElementById("new-card").click()`));
  // fenêtre construite à la volée (comme Compta / Candidatures : replaceChildren à chaque ouverture) — simulation du schéma
  await croix("fenêtre dynamique (schéma Compta)", () => p.eval(`(()=>{let d=document.getElementById("sim-dialog"); if(!d){d=document.createElement("dialog"); d.id="sim-dialog"; d.className="cp-dialog"; document.body.append(d)}
    d.replaceChildren(); const h=document.createElement("div"); h.className="cp-dlg-h"; const t=document.createElement("h3"); t.textContent="Fenêtre simulée"; const bt=document.createElement("button"); bt.className="btn"; bt.textContent="Fermer"; bt.onclick=()=>d.close(); h.append(t,bt); d.append(h);
    for(let i=0;i<60;i++){const q=document.createElement("p"); q.textContent="Ligne "+i+" de contenu pour forcer le défilement."; d.append(q)} d.showModal();})()`));
  // reconstruction du contenu pendant que la fenêtre est ouverte : la croix revient
  await p.eval(`(()=>{const d=document.getElementById("sim-dialog"); d.showModal(); d.replaceChildren(); const q=document.createElement("p"); q.textContent="reconstruit"; d.append(q)})()`); await sleep(300);
  check("contenu reconstruit pendant l'ouverture : la croix est remise", await p.eval(`!!document.querySelector("#sim-dialog>.px-x")`));
  await closeAll();

  // ---------- 4. menu : aucune fonction perdue, groupes, accès directs, état actif ----------
  await closeAll(); await setPx(EL);
  const vues = await p.eval(`JSON.stringify([...document.querySelectorAll("#nav .tab")].map(t=>t.dataset.view))`);
  const att = ["chat", "pdca", "compta", "kanban", "tasks", "reports", "engagements", "pilotage", "candidatures", "freelance", "marche", "relances", "memoire", "settings"];
  check("menu : toutes les rubriques existantes sont toujours présentes", att.every(v => JSON.parse(vues).includes(v)), vues);
  if (!vp.mobile) {
    const R = await p.eval(`(()=>{const q=s=>document.querySelector(s).getBoundingClientRect();const c=q('#nav .tab[data-view="chat"]'),a=q('#nav .tab[data-view="pdca"]'),n=q('#nav');return JSON.stringify({chat:[c.top,c.left,c.width],atoi:[a.top,a.left,a.width],nav:[n.top,n.left,n.width,n.height,innerHeight]})})()`);
    console.log(R);
  }
  await p.eval(`document.getElementById("nav-toggle")&&getComputedStyle(document.getElementById("nav-toggle")).display!=="none"&&document.getElementById("nav-toggle").click()`); await sleep(500);
  const direct = await p.eval(`(()=>{const c=document.querySelector('#nav .tab[data-view="chat"]'),a=document.querySelector('#nav .tab[data-view="pdca"]');const top=el=>el.getBoundingClientRect().top;const n=document.querySelector("#nav").getBoundingClientRect();const gts=[...document.querySelectorAll(".px-gt:not([hidden])")].map(g=>g.getBoundingClientRect().top);return JSON.stringify({chatH:c.getBoundingClientRect().height,atoiH:a.getBoundingClientRect().height,firstGroup:Math.min(...gts),chatTop:top(c),atoiTop:top(a)})})()`);
  const D = JSON.parse(direct);
  check("menu : Conversation et À toi en accès direct, avant tous les groupes", D.chatTop < D.firstGroup && D.atoiTop < D.firstGroup && D.chatH >= 44 && D.atoiH >= 44, direct);
  await p.shot(`${OUT}/${name}-menu-groupes.png`);
  // replier / déplier, persistance
  const groupes = await p.eval(`JSON.stringify([...document.querySelectorAll(".px-gt:not([hidden])")].map(g=>[g.dataset.pxg,g.getAttribute("aria-expanded"),g.getBoundingClientRect().height]))`);
  console.log(groupes);
  check("menu : chaque titre de groupe est une cible ≥ 40 px", JSON.parse(groupes).every(g => g[2] >= 40));
  await p.eval(`document.querySelector('.px-gt[data-pxg="travail"]').click()`); await sleep(250);
  check("menu : replier un groupe masque ses rubriques", await p.eval(`[...document.querySelectorAll('#nav .tab[data-pxg="travail"]')].every(t=>getComputedStyle(t).display==="none"||t.classList.contains("on"))`));
  await p.eval(`document.querySelector('.px-gt[data-pxg="travail"]').click()`); await sleep(250);
  check("menu : redéplier les affiche", await p.eval(`[...document.querySelectorAll('#nav .tab[data-pxg="travail"]:not([hidden])')].every(t=>getComputedStyle(t).display!=="none")`));
  // chaque rubrique atteignable
  const vis = JSON.parse(vues);
  let atteintes = 0, ratees = [];
  for (const v of vis) {
    await p.eval(`(()=>{const g=document.querySelector('#nav .tab[data-view="${v}"]').dataset.pxg; const gt=g&&document.querySelector('.px-gt[data-pxg="'+g+'"]'); if(gt&&gt.getAttribute("aria-expanded")==="false") gt.click(); })()`); await sleep(120);
    if (vp.mobile) await p.eval(`document.body.classList.contains("nav-open")||document.getElementById("nav-toggle").click()`);
    await p.eval(`document.querySelector('#nav .tab[data-view="${v}"]').click()`); await sleep(350);
    const ok = await p.eval(`document.getElementById("app-view").dataset.view==="${v}"&&!document.getElementById("view-${v}").hidden&&document.querySelector('#nav .tab[data-view="${v}"]').classList.contains("on")`);
    if (ok) atteintes++; else ratees.push(v);
  }
  check(`menu : les ${vis.length} rubriques s'ouvrent depuis le nouveau menu, état actif net`, atteintes === vis.length, ratees.join(","));
  // état actif net : la rubrique active est la seule marquée ; contraste du texte actif
  await p.eval(`(()=>{if(document.querySelector("#nav-toggle")&&getComputedStyle(document.querySelector("#nav-toggle")).display!=="none"&&!document.body.classList.contains("nav-open"))document.getElementById("nav-toggle").click()})()`); await sleep(300);
  check("menu : une seule rubrique active (aria-current)", await p.eval(`document.querySelectorAll('#nav .tab[aria-current="page"]').length===1&&document.querySelectorAll("#nav .tab.on").length===1`));

  // ---------- 5. contrastes (WCAG 2.2 AA, 4,5:1) ----------
  const contrast = await p.eval(`(()=>{const lum=c=>{const v=c.map(x=>{x/=255;return x<=.03928?x/12.92:Math.pow((x+.055)/1.055,2.4)});return .2126*v[0]+.7152*v[1]+.0722*v[2]};
    const rgba=s=>(s.match(/[\\d.]+/g)||[]).map(Number);
    const bgOf=e=>{let stack=[];for(let n=e;n;n=n.parentElement){const c=rgba(getComputedStyle(n).backgroundColor);if(c.length>=3&&(c[3]===undefined||c[3]>0))stack.push(c);if(c.length>=3&&(c[3]===undefined||c[3]>=1))break}let base=[15,23,42];for(const c of stack.reverse()){const a=c[3]===undefined?1:c[3];base=[0,1,2].map(i=>c[i]*a+base[i]*(1-a))}return base};
    const ratio=(e)=>{const f=rgba(getComputedStyle(e).color);const bg=bgOf(e);const a=f[3]===undefined?1:f[3];const fg=[0,1,2].map(i=>f[i]*a+bg[i]*(1-a));const [x,y]=[lum(fg),lum(bg)].sort((m,n)=>n-m);return Math.round(((x+.05)/(y+.05))*100)/100};
    const out={};const add=(k,s)=>{const e=document.querySelector(s);if(e&&e.getBoundingClientRect().width)out[k]=ratio(e)};
    add("titre groupe",".px-gt:not([hidden]) .px-gt-nom");add("rubrique",'#nav .tab[data-pxg]:not(.on)');add("rubrique active","#nav .tab.on");add("tuile Conversation",'#nav .tab[data-view="chat"]');add("pied menu",".px-foot-b");return JSON.stringify(out)})()`);
  console.log(contrast);
  const C = JSON.parse(contrast);
  check("contrastes ≥ 4,5:1 (titre de groupe, rubrique, rubrique active, tuile, pied)", Object.values(C).length >= 4 && Object.values(C).every(v => v >= 4.5), contrast);

  // ---------- 6. bandeau blanc inchangé quels que soient les jetons ----------
  const blanc = async () => p.eval(`(()=>{const h=document.querySelector("header.bar");const cs=getComputedStyle(h);return cs.backgroundColor+"|"+cs.color+"|"+Math.round(h.getBoundingClientRect().height)})()`);
  await setPx([]); const b0 = await blanc(); await setPx(EL); const b1 = await blanc();
  check("bandeau blanc identique avec et sans essai (couleur, encre, hauteur)", b0 === b1 && b0.startsWith("rgb(255, 255, 255)"), b0 + " / " + b1);

  // ---------- 7. À toi : choix indépendants avec aperçus ----------
  await openView("pdca"); await sleep(1200);
  const rows = await p.eval(`JSON.stringify([...document.querySelectorAll("#px-atoi .px-row")].map(r=>({k:r.dataset.pxe,imgs:[...r.querySelectorAll("img")].map(i=>i.complete&&i.naturalWidth>0),sw:r.querySelector(".px-sw").getAttribute("aria-checked"),chips:r.querySelectorAll(".px-chip").length})))`);
  const R7 = JSON.parse(rows);
  check("À toi : cinq choix, chacun avec aperçus avant et après chargés", R7.length === 5 && R7.every(r => r.imgs.length === 2 && r.imgs.every(Boolean) && r.chips === 2), rows);
  await p.eval(`document.querySelector('#px-atoi .px-row[data-pxe="relief"] .px-sw').scrollIntoView({block:"center"})`); await sleep(300);
  await p.shot(`${OUT}/${name}-a-toi-choix.png`);
  await p.eval(`document.querySelector('#px-atoi .px-row[data-pxe="relief"] .px-sw').click()`); await sleep(500);
  check("À toi : couper « relief » seul laisse les quatre autres actifs", (await attr()).split(" ").sort().join() === ["couleur", "fermer", "menu", "mouvement"].sort().join(), String(await attr()));
  let st = await api("/api/proto");
  check("état enregistré côté serveur (suit Thibaud d'un appareil à l'autre)", st.on.relief === false && st.on.menu === true);
  await p.eval(`document.querySelector('#px-atoi .px-row[data-pxe="couleur"] .px-chip[data-v="garde"]').click()`); await sleep(500);
  await p.eval(`document.querySelector('#px-atoi .px-row[data-pxe="mouvement"] .px-chip[data-v="retire"]').click()`); await sleep(500);
  st = await api("/api/proto");
  check("verdict par élément : couleur gardée, mouvement retiré, menu inchangé", st.verdict.couleur === "garde" && st.verdict.mouvement === "retire" && st.verdict.menu === "essai" && st.on.mouvement === false && st.on.couleur === true, JSON.stringify(st.verdict));
  await p.eval(`document.querySelector('#px-atoi .px-row[data-pxe="couleur"] .px-chip[data-v="garde"]').click()`); await sleep(400);
  st = await api("/api/proto");
  check("second appui sur Garder annule le verdict", st.verdict.couleur === "essai");

  // ---------- 8. bascule globale persistante + retour immédiat ----------
  await p.eval(`document.querySelector("#nav .px-foot-b").click()`); await sleep(500);
  check("pied de menu : un appui = ancienne interface (aucun jeton)", (await attr()) === null);
  st = await api("/api/proto");
  check("retour enregistré côté serveur", EL.every(k => st.on[k] === false));
  await p.goto(BASE + "/", 2500);
  check("rechargement : l'ancienne interface reste (persistance)", (await attr()) === null);
  const nb = await p.eval(`JSON.stringify({gt:[...document.querySelectorAll(".px-gt")].every(g=>getComputedStyle(g).display==="none"),order:[...document.querySelectorAll("#nav .tab")].every(t=>getComputedStyle(t).order==="0"),foot:!!document.querySelector("#nav .px-foot-b")&&getComputedStyle(document.querySelector("#nav .px-foot")).display!=="none"})`);
  check("ancienne interface rétablie : menu d'origine, point de retour en bas du menu", JSON.parse(nb).gt && JSON.parse(nb).order && JSON.parse(nb).foot, nb);
  await p.shot(`${OUT}/${name}-ancienne-interface.png`);
  await p.goto(BASE + "/?proto=on", 2500);
  check("lien d'urgence ?proto=on : essai complet remis", (await attr()).split(" ").length === 5, String(await attr()));
  check("l'adresse est nettoyée après le lien", await p.eval(`!/proto=/.test(location.search)`));
  await p.goto(BASE + "/?proto=off", 2500);
  check("lien d'urgence ?proto=off : ancienne interface", (await attr()) === null);
  st = await api("/api/proto");
  check("lien d'urgence propagé au serveur", EL.every(k => st.on[k] === false));
  await p.goto(BASE + "/?proto=on", 2500);

  // ---------- 9. mouvement réduit ----------
  await p.cmd("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
  await openView("reports"); await sleep(300);
  await p.eval(`document.getElementById("new-card").click()`); await sleep(300);
  const rm = await p.eval(`JSON.stringify({dlg:getComputedStyle(document.getElementById("card-dialog")).animationName,page:getComputedStyle(document.querySelector(".workspace>section:not([hidden])")).animationName,tab:getComputedStyle(document.querySelector("#nav .tab")).transitionProperty})`);
  check("mouvement réduit : plus de déplacement (fondu seul), aucune bascule d'échelle", JSON.parse(rm).dlg === "px-fade-only" && !/px-page|px-dlg/.test(rm), rm);
  await closeAll();
  await p.cmd("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "no-preference" }] });
  await openView("reports"); await sleep(300);
  await p.eval(`document.getElementById("new-card").click()`); await sleep(100);
  const nm = await p.eval(`getComputedStyle(document.getElementById("card-dialog")).animationName`);
  check("mouvement normal : entrée de fenêtre animée", /px-dlg|px-sheet/.test(nm), nm);
  await closeAll();

  // ---------- 10. erreurs console ----------
  const errs = p.consoleErrors().filter(e => !/favicon|ERR_|Failed to load resource/.test(e));
  check("aucune erreur JavaScript", errs.length === 0, errs.slice(0, 3).join(" | "));
} catch (e) { console.log("FAIL exception", e.message); fails++; }
b.close();
console.log(fails ? `ÉCHEC : ${fails}` : "TOUT PASSE");
process.exit(fails ? 1 : 0);
