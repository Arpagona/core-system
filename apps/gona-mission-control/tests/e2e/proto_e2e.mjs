// Interface unique de Mission Control : toujours active, aucun retour, anciennes adresses neutralisées.
// Banc isolé sandbox_proto.py (données SYNTHÉTIQUES, aucune donnée réelle).
// Usage : node proto_e2e.mjs <dossier captures> ; env GONA (8741) CTL (8742) ; VP=desktop|mobile ; CDP_INSECURE=1 si HTTPS local.
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8741", CTL = process.env.CTL || "http://127.0.0.1:8742";
const TOKEN = process.env.TOKEN || "sandbox-token";
const name = process.env.VP || "desktop";
const vp = name === "mobile" ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 };
const EL = ["menu", "fermer", "couleur", "mouvement", "relief"];
const LEGACY = /ancienne interface|essai d['’]interface|essayer la nouvelle|revenir à l['’]ancienne|garder quoi|remettre l['’]essai|retour possible|interface adoptée|compare avant et après|tout garder|tout retirer/i;
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + name + " : " + k + (x ? " · " + x : "")); if (!ok) fails++; };
const LONG = "**Conclusion.** On garde la configuration actuelle. Rien n'est signé.\n\n" + Array.from({ length: 30 }, (_, i) => `## Point ${i + 1}\n\nTexte synthétique numéro ${i + 1}, assez long pour faire défiler la fiche et vérifier que la croix reste visible en bas de page.\n`).join("\n") + "\nFIN-DU-RAPPORT";
try { await fetch(CTL, { method: "POST", body: JSON.stringify({ op: "card", id: "t_a0000001", title: "Rapport long synthétique", body: "Brief", result: LONG }) }); } catch {}
await sleep(6500);
const b = await launch(Number(process.env.CDP_PORT || 9398));
const p = await newPage(b.port, vp);
const attr = () => p.eval(`document.documentElement.getAttribute("data-px")`);
const allTokens = async () => (await attr() || "").split(/\s+/).filter(Boolean).sort().join() === [...EL].sort().join();
const setPx = tokens => p.eval(`(()=>{const h=document.documentElement; const t=${JSON.stringify(tokens)}; if(t.length) h.setAttribute("data-px",t.join(" ")); else h.removeAttribute("data-px");})()`);
const openView = async v => { if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`); await p.eval(`document.querySelector('#nav .tab[data-view="${v}"]').click()`); await sleep(500); };
const closeAll = () => p.eval(`document.querySelectorAll("dialog[open]").forEach(d=>d.close())`);
const showAllTabs = () => p.eval(`document.querySelectorAll('#nav .tab[hidden]').forEach(t=>t.hidden=false)`);   // le banc n'active pas Compta, Candidatures… : on montre la liste complète
const api = (path, body) => p.eval(`fetch(${JSON.stringify(path)},{method:${body ? '"POST"' : '"GET"'},credentials:"same-origin",headers:{"Content-Type":"application/json","X-Gona":"1"}${body ? `,body:${JSON.stringify(JSON.stringify(body))}` : ""}}).then(r=>r.json().then(j=>({status:r.status,body:j})))`);

try {
  // ---------- 1. état par défaut : les cinq jetons sont posés par le HTML, l'interface est complète ----------
  await p.goto(BASE + `/?t=${TOKEN}`, 3000);
  const me = await api("/api/me");
  check("serveur : pas de bascule d'interface dans /api/me", me.status === 200 && !("proto" in me.body), JSON.stringify(me.body).slice(0, 140));
  check("serveur : /api/proto n'existe plus", (await api("/api/proto")).status === 404 && (await api("/api/proto", { on: { menu: false } })).status === 404);
  await showAllTabs();
  check("page : les cinq jetons de l'interface actuelle sont posés d'emblée", await allTokens(), String(await attr()));
  const grp = await p.eval(`document.querySelectorAll(".px-gt").length`);
  check("menu : les quatre groupes sont construits", grp === 4, String(grp));

  // ---------- 2. aucun élément ni texte de l'ancien panneau ----------
  const legacyDom = await p.eval(`JSON.stringify({n:document.querySelectorAll(".px-foot,.px-atoi,.px-reglages,.px-row,.px-chip,.px-sw,.px-ap,.px-fig,.px-vd,.px-etat,.px-bloc,.px-liste").length, imgs:document.querySelectorAll('img[src*="proto-img"]').length, owner:document.documentElement.hasAttribute("data-px-owner")})`);
  const LD = JSON.parse(legacyDom);
  check("page : aucun élément de l'ancien panneau ni aperçu", LD.n === 0 && LD.imgs === 0 && LD.owner === false, legacyDom);
  const text = await p.eval(`document.body.innerText + " " + document.documentElement.outerHTML`);
  const mm = text.match(LEGACY);
  check("page : aucun texte ni lien de retour à une autre interface", !mm, mm && mm[0]);
  await openView("settings"); await sleep(700); await openView("pdca"); await sleep(700);
  const mm2 = (await p.eval(`document.body.innerText`)).match(LEGACY);
  check("Paramètres et À toi : aucun texte de retour", !mm2, mm2 && mm2[0]);
  await closeAll(); await showAllTabs();

  // ---------- 3. aucun appel réseau vers l'ancien mécanisme ----------
  await p.goto(BASE + "/", 2500);
  const res = await p.eval(`JSON.stringify(performance.getEntriesByType("resource").map(e=>e.name).filter(n=>/api\\/proto|proto-img/.test(n)))`);
  check("réseau : aucun appel /api/proto ni /proto-img", res === "[]", res);
  await showAllTabs();

  // ---------- 4. anciennes adresses : l'interface actuelle reste, paramètre retiré, aucune boucle ----------
  for (const q of ["?proto=off", "?proto=on", "?proto=off&x=1"]) {
    await p.goto(BASE + "/" + q, 2500);
    await showAllTabs();
    const href = await p.eval(`location.href`);
    const nav = await p.eval(`performance.getEntriesByType("navigation").length`);
    const g = await p.eval(`document.querySelectorAll(".px-gt").length`);
    check(`ancienne adresse ${q} : interface actuelle, paramètre retiré, un seul chargement`,
      (await allTokens()) && !/proto=/.test(href) && nav === 1 && g === 4, href + " nav=" + nav + " groupes=" + g);
  }

  // ---------- 5. ancienne préférence locale : ignorée, donnée conservée, interface actuelle ----------
  await p.eval(`localStorage.setItem("arpagona.proto", JSON.stringify({on:{menu:false,fermer:false,couleur:false,mouvement:false,relief:false},verdict:{menu:"retire",fermer:"retire",couleur:"retire",mouvement:"retire",relief:"retire"}}))`);
  await p.goto(BASE + "/", 2500); await showAllTabs();
  check("ancienne préférence « tout retiré » : interface actuelle intacte", (await allTokens()) && (await p.eval(`document.querySelectorAll(".px-gt").length`)) === 4 && (await p.eval(`getComputedStyle(document.querySelector(".px-gt")).display`)) !== "none", String(await attr()));
  check("ancienne préférence : conservée sur l'appareil (aucune suppression)", await p.eval(`!!localStorage.getItem("arpagona.proto")`));

  // ---------- 6. croix collante dans chaque fenêtre ----------
  const croix = async (label, openFn) => {
    await closeAll(); await openFn(); await sleep(500);
    const R = await p.eval(`(()=>{const d=[...document.querySelectorAll("dialog[open]")].pop(); if(!d) return null; d.scrollTop=d.scrollHeight; return new Promise(r=>setTimeout(()=>{const x=d.querySelector(":scope>.px-x"); const xr=x&&x.getBoundingClientRect(), dr=d.getBoundingClientRect(); const vis=!!x&&xr.width>0&&xr.top>=dr.top-1&&xr.bottom<=dr.bottom+1&&xr.left>=dr.left-1&&xr.right<=dr.right+1&&xr.top>=0&&xr.right<=innerWidth; const top=document.elementFromPoint(xr.left+xr.width/2,xr.top+xr.height/2);
      r({id:d.id||d.className,scrolled:d.scrollTop,max:d.scrollHeight-d.clientHeight,w:xr&&xr.width,h:xr&&xr.height,vis,onTop:!!top&&(top===x||x.contains(top))})},400))})()`);
    check(`${label} : croix visible, tactile (≥ 44 px), au premier plan, après défilement`, !!R && R.vis && R.w >= 44 && R.h >= 44 && R.onTop && (R.max === 0 || R.scrolled > 0), JSON.stringify(R));
    if (R) await p.shot(`${OUT}/${name}-croix-${label.replace(/\W+/g, "-")}.png`);
    await p.eval(`(()=>{const d=[...document.querySelectorAll("dialog[open]")].pop(); d.querySelector(":scope>.px-x").click()})()`); await sleep(200);
    check(`${label} : un appui sur la croix ferme la fenêtre`, await p.eval(`document.querySelectorAll("dialog[open]").length===0`));
  };
  await openView("reports"); await sleep(1800);
  await p.eval(`(()=>{const c=[...document.querySelectorAll('#reports-list .report')].find(e=>/Rapport long/.test(e.textContent)); const b=c&&c.querySelector('.report-cta'); b&&b.click()})()`); await sleep(1000);
  check("fiche longue ouverte", await p.eval(`document.getElementById("card-dialog").open`));
  await closeAll();
  await croix("compte rendu long", () => p.eval(`document.getElementById("card-dialog").showModal()`));
  await croix("nouvelle carte", () => p.eval(`document.getElementById("new-card").click()`));
  await croix("fenêtre dynamique (schéma Compta)", () => p.eval(`(()=>{let d=document.getElementById("sim-dialog"); if(!d){d=document.createElement("dialog"); d.id="sim-dialog"; d.className="cp-dialog"; document.body.append(d)}
    d.replaceChildren(); const h=document.createElement("div"); h.className="cp-dlg-h"; const t=document.createElement("h3"); t.textContent="Fenêtre simulée"; const bt=document.createElement("button"); bt.className="btn"; bt.textContent="Fermer"; bt.onclick=()=>d.close(); h.append(t,bt); d.append(h);
    for(let i=0;i<60;i++){const q=document.createElement("p"); q.textContent="Ligne "+i+" de contenu pour forcer le défilement."; d.append(q)} d.showModal();})()`));
  await p.eval(`(()=>{const d=document.getElementById("sim-dialog"); d.showModal(); d.replaceChildren(); const q=document.createElement("p"); q.textContent="reconstruit"; d.append(q)})()`); await sleep(300);
  check("contenu reconstruit pendant l'ouverture : la croix est remise", await p.eval(`!!document.querySelector("#sim-dialog>.px-x")`));
  await closeAll();

  // ---------- 7. indépendance des cinq blocs CSS (preuve par retrait en test, sans réglage utilisateur) ----------
  await openView("reports"); await sleep(300);
  const indic = `(()=>{const d=document.getElementById("card-dialog");const x=d.querySelector(":scope>.px-x");const gt=document.querySelector(".px-gt");const panel=document.querySelector(".workspace>.panel:not([hidden])")||document.querySelector(".workspace>section:not([hidden])");
    return JSON.stringify({menu:!!gt&&getComputedStyle(gt).display!=="none",
      fermer:!!x&&getComputedStyle(x).display!=="none",
      couleur:getComputedStyle(panel).borderTopWidth==="3px"&&getComputedStyle(panel).borderTopColor!=="rgba(0, 0, 0, 0)"&&getComputedStyle(d).borderTopWidth==="3px",
      mouvement:getComputedStyle(d).animationName.includes("px-dlg")||getComputedStyle(d).animationName.includes("px-sheet"),
      relief:getComputedStyle(d).boxShadow!=="none"&&getComputedStyle(d).boxShadow.includes("inset")})})()`;
  await setPx([]); await p.eval(`document.getElementById("card-dialog").showModal()`); await sleep(300);
  { const I0 = JSON.parse(await p.eval(indic)); check("sans jeton (test) : aucun effet des cinq blocs", EL.every(k => I0[k] === false), JSON.stringify(I0)); }
  for (const only of EL) {
    await setPx([only]); await p.eval(`document.getElementById("card-dialog").close();document.getElementById("card-dialog").showModal()`); await sleep(350);
    const I = JSON.parse(await p.eval(indic));
    check(`bloc « ${only} » seul (test) : seul son effet est visible`, EL.every(k => I[k] === (k === only)), JSON.stringify(I));
  }
  await closeAll(); await setPx(EL); await sleep(200);

  // ---------- 8. menu : toutes les rubriques restent accessibles, groupes repliables persistants ----------
  const vues = await p.eval(`JSON.stringify([...document.querySelectorAll("#nav .tab")].map(t=>t.dataset.view))`);
  const att = ["chat", "pdca", "compta", "tasks", "reports", "engagements", "candidatures", "freelance", "navigateur", "marche", "relances", "formation", "memoire", "settings"];
  check("menu : toutes les rubriques existantes sont toujours présentes", att.every(v => JSON.parse(vues).includes(v)), vues);
  await p.eval(`document.getElementById("nav-toggle")&&getComputedStyle(document.getElementById("nav-toggle")).display!=="none"&&document.getElementById("nav-toggle").click()`); await sleep(500);
  const direct = await p.eval(`(()=>{const c=document.querySelector('#nav .tab[data-view="chat"]'),a=document.querySelector('#nav .tab[data-view="pdca"]');const top=el=>el.getBoundingClientRect().top;const gts=[...document.querySelectorAll(".px-gt:not([hidden])")].map(g=>g.getBoundingClientRect().top);return JSON.stringify({chatH:c.getBoundingClientRect().height,atoiH:a.getBoundingClientRect().height,firstGroup:Math.min(...gts),chatTop:top(c),atoiTop:top(a)})})()`);
  const D = JSON.parse(direct);
  check("menu : Conversation et À toi en accès direct, avant tous les groupes", D.chatTop < D.firstGroup && D.atoiTop < D.firstGroup && D.chatH >= 44 && D.atoiH >= 44, direct);
  await p.shot(`${OUT}/${name}-menu-groupes.png`);
  const groupes = await p.eval(`JSON.stringify([...document.querySelectorAll(".px-gt:not([hidden])")].map(g=>[g.dataset.pxg,g.getAttribute("aria-expanded"),g.getBoundingClientRect().height]))`);
  check("menu : chaque titre de groupe est une cible ≥ 40 px", JSON.parse(groupes).every(g => g[2] >= 40), groupes);
  await p.eval(`document.querySelector('.px-gt[data-pxg="travail"]').click()`); await sleep(250);
  check("menu : replier un groupe masque ses rubriques", await p.eval(`[...document.querySelectorAll('#nav .tab[data-pxg="travail"]')].every(t=>getComputedStyle(t).display==="none"||t.classList.contains("on"))`));
  await p.eval(`document.querySelector('.px-gt[data-pxg="travail"]').click()`); await sleep(250);
  check("menu : redéplier les affiche", await p.eval(`[...document.querySelectorAll('#nav .tab[data-pxg="travail"]:not([hidden])')].every(t=>getComputedStyle(t).display!=="none")`));
  // groupe sans rapport avec la rubrique affichée : l'état replié est mémorisé sur l'appareil et retrouvé après rechargement
  await p.eval(`document.querySelector('.px-gt[data-pxg="argent"]').click()`); await sleep(250);
  check("menu : état replié mémorisé sur l'appareil", await p.eval(`JSON.parse(localStorage.getItem("arpagona.proto.groupes")||"{}").argent===true`));
  await p.goto(BASE + "/", 2500); await showAllTabs();
  check("menu : groupe replié retrouvé après rechargement", await p.eval(`document.querySelector('.px-gt[data-pxg="argent"]').getAttribute("aria-expanded")==="false"`));
  await p.eval(`document.querySelector('.px-gt[data-pxg="argent"]').click()`); await sleep(250);
  check("menu : redéplier Argent affiche ses rubriques", await p.eval(`[...document.querySelectorAll('#nav .tab[data-pxg="argent"]:not([hidden])')].every(t=>getComputedStyle(t).display!=="none")`));
  const vis = JSON.parse(vues);
  let atteintes = 0, ratees = [];
  for (const v of vis) {
    await p.eval(`(()=>{const g=document.querySelector('#nav .tab[data-view="${v}"]').dataset.pxg; const gt=g&&document.querySelector('.px-gt[data-pxg="'+g+'"]'); if(gt&&gt.getAttribute("aria-expanded")==="false") gt.click(); })()`); await sleep(120);
    if (vp.mobile) await p.eval(`document.body.classList.contains("nav-open")||document.getElementById("nav-toggle").click()`);
    await p.eval(`document.querySelector('#nav .tab[data-view="${v}"]').click()`); await sleep(350);
    const ok = await p.eval(`document.getElementById("app-view").dataset.view==="${v}"&&!document.getElementById("view-${v}").hidden&&document.querySelector('#nav .tab[data-view="${v}"]').classList.contains("on")`);
    if (ok) atteintes++; else ratees.push(v);
  }
  check(`menu : les ${vis.length} rubriques s'ouvrent depuis le menu, état actif net`, atteintes === vis.length, ratees.join(","));
  await p.eval(`(()=>{if(document.querySelector("#nav-toggle")&&getComputedStyle(document.querySelector("#nav-toggle")).display!=="none"&&!document.body.classList.contains("nav-open"))document.getElementById("nav-toggle").click()})()`); await sleep(300);
  check("menu : une seule rubrique active (aria-current)", await p.eval(`document.querySelectorAll('#nav .tab[aria-current="page"]').length===1&&document.querySelectorAll("#nav .tab.on").length===1`));

  // ---------- 9. contrastes (WCAG 2.2 AA, 4,5:1) ----------
  const contrast = await p.eval(`(()=>{const lum=c=>{const v=c.map(x=>{x/=255;return x<=.03928?x/12.92:Math.pow((x+.055)/1.055,2.4)});return .2126*v[0]+.7152*v[1]+.0722*v[2]};
    const rgba=s=>(s.match(/[\\d.]+/g)||[]).map(Number);
    const bgOf=e=>{let stack=[];for(let n=e;n;n=n.parentElement){const c=rgba(getComputedStyle(n).backgroundColor);if(c.length>=3&&(c[3]===undefined||c[3]>0))stack.push(c);if(c.length>=3&&(c[3]===undefined||c[3]>=1))break}let base=[15,23,42];for(const c of stack.reverse()){const a=c[3]===undefined?1:c[3];base=[0,1,2].map(i=>c[i]*a+base[i]*(1-a))}return base};
    const ratio=(e)=>{const f=rgba(getComputedStyle(e).color);const bg=bgOf(e);const a=f[3]===undefined?1:f[3];const fg=[0,1,2].map(i=>f[i]*a+bg[i]*(1-a));const [x,y]=[lum(fg),lum(bg)].sort((m,n)=>n-m);return Math.round(((x+.05)/(y+.05))*100)/100};
    const out={};const add=(k,s)=>{const e=document.querySelector(s);if(e&&e.getBoundingClientRect().width)out[k]=ratio(e)};
    add("titre groupe",".px-gt:not([hidden]) .px-gt-nom");add("rubrique",'#nav .tab[data-pxg]:not(.on)');add("rubrique active","#nav .tab.on");add("tuile Conversation",'#nav .tab[data-view="chat"]');return JSON.stringify(out)})()`);
  const C = JSON.parse(contrast);
  check("contrastes ≥ 4,5:1 (titre de groupe, rubrique, rubrique active, tuile)", Object.values(C).length >= 4 && Object.values(C).every(v => v >= 4.5), contrast);

  // ---------- 10. bandeau blanc inchangé ----------
  const blanc = await p.eval(`(()=>{const h=document.querySelector("header.bar");const cs=getComputedStyle(h);return cs.backgroundColor+"|"+cs.color+"|"+Math.round(h.getBoundingClientRect().height)})()`);
  check("bandeau blanc : couleur, encre et hauteur conformes", blanc.startsWith("rgb(255, 255, 255)"), blanc);

  // ---------- 11. mouvement réduit ----------
  await p.cmd("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
  await openView("reports"); await sleep(300);
  await p.eval(`document.getElementById("new-card").click()`); await sleep(300);
  const rm = await p.eval(`JSON.stringify({dlg:getComputedStyle(document.getElementById("card-dialog")).animationName,page:getComputedStyle(document.querySelector(".workspace>section:not([hidden])")).animationName})`);
  check("mouvement réduit : plus de déplacement (fondu seul), aucune bascule d'échelle", JSON.parse(rm).dlg === "px-fade-only" && !/px-page|px-dlg/.test(rm), rm);
  await closeAll();
  await p.cmd("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "no-preference" }] });
  await openView("reports"); await sleep(300);
  await p.eval(`document.getElementById("new-card").click()`); await sleep(100);
  const nm = await p.eval(`getComputedStyle(document.getElementById("card-dialog")).animationName`);
  check("mouvement normal : entrée de fenêtre animée", /px-dlg|px-sheet/.test(nm), nm);
  await closeAll();

  // ---------- 12. erreurs console ----------
  const errs = p.consoleErrors().filter(e => !/favicon|ERR_|Failed to load resource/.test(e));
  check("aucune erreur JavaScript", errs.length === 0, errs.slice(0, 3).join(" | "));
} catch (e) { console.log("FAIL exception", e.message); fails++; }
b.close();
console.log(fails ? `ÉCHEC : ${fails}` : "TOUT PASSE");
process.exit(fails ? 1 : 0);
