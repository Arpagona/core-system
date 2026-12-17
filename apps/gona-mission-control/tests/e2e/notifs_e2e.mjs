// Pastilles et lecture synchronisée (banc isolé notifs_banc.py) : deux appareils = deux navigateurs aux profils séparés.
// « Android » (mobile, menu replié) et « Ryzen » (bureau). Données synthétiques ; rien n'est envoyé.
// Usage (via notifs_banc.py) : node notifs_e2e.mjs <dossier captures>
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8841", CTL = process.env.CTL || "http://127.0.0.1:8842";
const ctl = body => fetch(CTL, { method: "POST", body: JSON.stringify(body) });
const bA = await launch(9371), bR = await launch(9372), bN = await launch(9373);
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const badge = (p, id) => p.eval(`(()=>{const b=document.getElementById(${JSON.stringify(id)});return b&&!b.hidden?b.textContent:""})()`);
const snap = p => p.eval(`fetch("/api/notifs").then(r=>r.json())`);
const openMenu = p => p.eval(`document.getElementById("nav-toggle")&&getComputedStyle(document.getElementById("nav-toggle")).display!=="none"&&!document.body.classList.contains("nav-open")&&document.getElementById("nav-toggle").click()`);
const tab = (p, v) => p.eval(`document.querySelector('.tab[data-view="${v}"]').click()`);
try {
  await sleep(6500);   // premier passage du lecteur
  const A = await newPage(bA.port, { width: 390, height: 844, mobile: true });
  const R = await newPage(bR.port, { width: 1440, height: 900 });
  await A.goto(BASE + "/?t=sandbox-token", 2500); await R.goto(BASE + "/?t=sandbox-token", 2500);
  check("deux appareils chargés", await A.waitFor(`!document.getElementById("app-view").hidden`, 8000) && await R.waitFor(`!document.getElementById("app-view").hidden`, 8000));
  check("rien à zéro : seules les 2 questions synthétiques (À toi) sont signalées au départ ; aucun non lu, aucune autre pastille", !(await badge(R, "reports-badge")) && !(await badge(R, "relances-badge")) && !(await badge(R, "tasks-badge")) && (await badge(R, "atoi-badge")) === "2" && (await badge(A, "nav-badge")) === "2", "À toi=" + await badge(R, "atoi-badge") + " menu=" + await badge(A, "nav-badge"));

  // trois comptes rendus de cartes terminées + un brief planifié
  for (const [id, titre] of [["t_c0000001", "Rapport synthétique Un"], ["t_c0000002", "Rapport synthétique Deux"], ["t_c0000003", "Rapport synthétique Trois"]]) {
    await ctl({ op: "card", id, title: titre, result: "Livrable vérifié du banc : " + titre + ".\n\n## Conclusion\nTout est conforme." }); await sleep(1100);
  }
  await ctl({ op: "cron_report", job: "job_brief", text: "Brief du banc : tout est calme." });
  const okA = await A.waitFor(`document.getElementById("reports-badge")&&!document.getElementById("reports-badge").hidden&&Number(document.getElementById("reports-badge").textContent)>=4`, 40000);
  const okR = await R.waitFor(`document.getElementById("reports-badge")&&!document.getElementById("reports-badge").hidden&&Number(document.getElementById("reports-badge").textContent)>=4`, 40000);
  check("Comptes rendus : même compteur sur Android et Ryzen sans rechargement", okA && okR, "A=" + await badge(A, "reports-badge") + " R=" + await badge(R, "reports-badge"));
  const N0 = Number(await badge(R, "reports-badge"));
  check("Android menu replié : un seul signal agrégé « Menu » = non lus + à traiter, chaque élément compté une fois", Number(await badge(A, "nav-badge")) === N0 + 2 && (await snap(A)).total.n === N0 + 2, "menu=" + await badge(A, "nav-badge") + " (non lus " + N0 + " + à traiter 2)");
  check("Ryzen : les pastilles sont dans le menu latéral, pas de signal agrégé superposé", (await badge(R, "nav-badge")) === "" || await R.eval(`getComputedStyle(document.getElementById("nav-toggle")).display==="none"`));
  check("accessibilité : aria-label lisible « N non lus »", /non lus?/.test(await R.eval(`document.getElementById("reports-badge").getAttribute("aria-label")||""`)));
  await A.shot(`${OUT}/android-1-menu-signal.png`);
  await R.shot(`${OUT}/ryzen-1-pastilles.png`);

  // ouvrir Comptes rendus ne marque rien comme lu à lui seul pour les rapports longs (qui demandent un geste) : on mesure ensuite
  await openMenu(A); await tab(A, "reports"); await tab(R, "reports");
  check("liste affichée, rapports non lus repérés « Non lu »", await R.waitFor(`document.querySelectorAll("#reports-list article.report[data-unread]").length>=3`, 8000), "n=" + await R.eval(`document.querySelectorAll("#reports-list article.report[data-unread]").length`));
  await sleep(3500);   // lecture par affichage de ~2 s pour les tuiles entièrement visibles
  const apresAffichage = await snap(R);
  const nA = (apresAffichage.unread || []).length;
  check("lecture serveur : N'importe quel non lu restant est connu des deux appareils, même liste", JSON.stringify((await snap(A)).unread) === JSON.stringify(apresAffichage.unread), "restants=" + nA);

  // le geste explicite : ouvrir un compte rendu précis sur Android
  const cle = await R.eval(`(()=>{const a=document.querySelector("#reports-list article.report[data-unread]");return a?a.dataset.key:""})()`);
  if (cle) {
    const avant = Number(await badge(R, "reports-badge"));
    await A.eval(`(()=>{const a=document.querySelector('#reports-list article.report[data-key="${cle}"] button');a&&a.click();return 1})()`);
    check("lecture sur Android : la pastille de Ryzen baisse de 1 sans rechargement", await R.waitFor(`(()=>{const b=document.getElementById("reports-badge");const n=b&&!b.hidden?Number(b.textContent):0;return n===${avant - 1}})()`, 6000), "avant=" + avant + " après=" + await badge(R, "reports-badge"));
    check("ce compte rendu a perdu son repère « Non lu » sur Ryzen, les autres le gardent", await R.eval(`!document.querySelector('#reports-list article.report[data-key="${cle}"]').hasAttribute("data-unread")`) && (avant - 1 === 0 || await R.eval(`document.querySelectorAll("#reports-list article.report[data-unread]").length>=1`)));
  } else check("(tous déjà lus par affichage : test du geste explicite non applicable)", true);

  // sens inverse : un autre non lu lu sur Ryzen, Android suit
  const cle2 = await R.eval(`(()=>{const a=document.querySelector("#reports-list article.report[data-unread]");return a?a.dataset.key:""})()`);
  if (cle2) {
    const avant = Number(await badge(A, "reports-badge") || 0) || Number(await badge(A, "nav-badge") || 0);
    await R.eval(`(()=>{const a=document.querySelector('#reports-list article.report[data-key="${cle2}"] button');a&&a.click();return 1})()`);
    check("lecture sur Ryzen : Android se met à jour seul", await A.waitFor(`!document.querySelector('#reports-list article.report[data-key="${cle2}"]')?.hasAttribute("data-unread")`, 6000));
  }

  // groupe de menu replié : la rubrique « Comptes rendus » reste signalée sur le titre du groupe, et suit les lectures
  const grp = await R.eval(`document.querySelector('.tab[data-view="reports"]').dataset.pxg||""`);
  if (grp) {
    await R.eval(`(()=>{const b=document.querySelector('.px-gt[data-pxg="${grp}"]');if(b.getAttribute("aria-expanded")==="true")b.click();return 1})()`);
    const nTab = Number(await badge(R, "reports-badge") || 0);
    check("groupe « Travail » replié : son titre porte le total des non lus du groupe", await R.waitFor(`(()=>{const n=document.querySelector('.px-gt[data-pxg="${grp}"] .px-gt-n');return n&&!n.hidden&&Number(n.textContent)>=${nTab}&&${nTab}>0})()`, 4000) || nTab === 0, "groupe=" + await R.eval(`document.querySelector('.px-gt[data-pxg="${grp}"] .px-gt-n').textContent`) + " rubrique=" + nTab);
    await R.shot(`${OUT}/ryzen-1b-groupe-replie.png`);
    await R.eval(`(()=>{const b=document.querySelector('.px-gt[data-pxg="${grp}"]');if(b.getAttribute("aria-expanded")==="false")b.click();return 1})()`);
  }

  // À toi : une question synthétique (action à faire) reste tant qu'elle n'est pas résolue, distincte du non lu
  await sleep(1200);
  const s1 = await snap(R);
  check("À toi : les 2 questions synthétiques sont comptées « à traiter » (pas « non lu »)", s1.rub.pdca && s1.rub.pdca.action === 2 && !s1.rub.pdca.unread, JSON.stringify(s1.rub.pdca));
  check("pastille À toi visible partout avec 2 (rouge « action », pas creuse)", (await badge(R, "atoi-badge")) === "2" && await R.eval(`document.getElementById("atoi-badge").dataset.kind==="action"`));
  await tab(R, "pdca");
  check("lire À toi ne retire pas l'action", await R.waitFor(`document.querySelector("#atoi-qcm .atoi-qcm-carte")`, 8000) && (await badge(R, "atoi-badge")) === "2");
  await R.shot(`${OUT}/ryzen-2-a-toi.png`);
  await R.eval(`document.querySelector("#atoi-qcm .atoi-choix.reco").click()`);
  check("répondre à une question : À toi passe à 1 sur Ryzen", await R.waitFor(`document.getElementById("atoi-badge").textContent==="1"&&!document.getElementById("atoi-badge").hidden`, 8000));
  check("… et sur Android sans rechargement", await A.waitFor(`document.getElementById("atoi-badge").textContent==="1"`, 8000), "A=" + await badge(A, "atoi-badge"));
  await R.eval(`document.querySelector("#atoi-qcm .atoi-choix.reco").click()`);
  check("dernière question résolue : pastille À toi disparaît (rien à zéro)", await R.waitFor(`document.getElementById("atoi-badge").hidden`, 8000) && await A.waitFor(`document.getElementById("atoi-badge").hidden`, 8000));

  // tout lire, dernier non lu, zéro partout
  await R.eval(`(()=>{const b=document.getElementById("reports-readall");b&&!b.hidden&&b.click();return 1})()`);
  await tab(R, "reports");
  await R.eval(`(()=>{const b=document.getElementById("reports-readall");b&&!b.hidden&&b.click();return 1})()`);
  check("tout lu : plus aucune pastille ni signal « Menu » sur Android", await A.waitFor(`document.getElementById("reports-badge").hidden&&document.getElementById("nav-badge").hidden`, 8000), "total=" + JSON.stringify((await snap(A)).total));
  await A.shot(`${OUT}/android-2-tout-lu.png`);

  // reprise après déconnexion : nouvelle page sur le même appareil + appareil neuf jamais vu
  A.close(); const A2 = await newPage(bA.port, { width: 390, height: 844, mobile: true });
  await A2.goto(BASE + "/?t=sandbox-token", 3000);
  check("réouverture Android : toujours rien (état conservé côté serveur)", await A2.waitFor(`!document.getElementById("app-view").hidden`, 8000) && !(await badge(A2, "reports-badge")) && !(await badge(A2, "nav-badge")));
  const N = await newPage(bN.port, { width: 390, height: 844, mobile: true });
  await N.goto(BASE + "/?t=sandbox-token", 3000);
  check("appareil neuf : l'état de lecture est celui du serveur (pas de réveil de l'historique)", await N.waitFor(`!document.getElementById("app-view").hidden`, 8000) && !(await badge(N, "reports-badge")));
  // un nouveau rapport arrive : il est non lu partout
  await ctl({ op: "card", id: "t_c0000004", title: "Rapport synthétique Quatre", result: "Dernier non lu du banc." });
  check("nouveau compte rendu : non lu = 1 sur les trois appareils", await A2.waitFor(`document.getElementById("nav-badge")&&!document.getElementById("nav-badge").hidden&&document.getElementById("nav-badge").textContent==="1"`, 40000) && await R.waitFor(`document.getElementById("reports-badge").textContent==="1"`, 8000) && await N.waitFor(`document.getElementById("nav-badge").textContent==="1"`, 8000));
  await A2.shot(`${OUT}/android-3-dernier-non-lu.png`);
  // coupure du flux : l'appareil rattrape à la reconnexion (lecture faite hors ligne, rejouée)
  await R.eval(`fetch("/api/notifs/read",{method:"POST",headers:{"Content-Type":"application/json","X-Gona":"1"},body:JSON.stringify({all:true})}).then(r=>r.status)`);
  check("lecture faite ailleurs : Android et appareil neuf passent à zéro sans rechargement", await A2.waitFor(`document.getElementById("nav-badge").hidden`, 8000) && await N.waitFor(`document.getElementById("nav-badge").hidden`, 8000));
  const errs = [A2, R, N].flatMap(p => p.consoleErrors()).filter(e => !/favicon|Failed to load resource/.test(e));
  check("aucune erreur JavaScript dans la console", errs.length === 0, errs.slice(0, 2).join(" | "));
} catch (e) { console.log("FAIL exception · " + e.message); fails++; }
finally { bA.close(); bR.close(); bN.close(); }
console.log(fails ? `${fails} ÉCHEC(S)` : "TOUT PASSE");
process.exit(fails ? 1 : 0);
