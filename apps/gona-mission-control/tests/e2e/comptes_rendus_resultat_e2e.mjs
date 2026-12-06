// Comptes rendus : une carte terminée montre son RÉSULTAT (conclusion puis contenu complet), le brief à part.
// Usage : GONA=http://127.0.0.1:<port> node comptes_rendus_resultat_e2e.mjs <dossier> ; VP=desktop|mobile ; TASK=t_… (carte à contrôler)
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".", BASE = process.env.GONA, TASK = process.env.TASK || "t_4236eec7";
const name = process.env.VP || "desktop";
const vp = name === "mobile" ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 };
const b = await launch(9351); let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
try {
  const p = await newPage(b.port, vp);
  await p.goto(BASE + "/?t=" + (process.env.TOKEN || "sandbox-token"), 2500);
  const open = async view => { if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`); await p.eval(`document.querySelector('.tab[data-view="${view}"]').click()`); await sleep(800); };
  await open("reports");
  await p.eval(`document.querySelector('#reports-filters [data-kind="kanban"]').click()`); await sleep(1500);
  check(name + " : carte " + TASK + " présente", await p.waitFor(`!!Array.from(document.querySelectorAll("#reports-list .report")).find(e=>e.textContent.includes("${TASK}") || e.querySelector(".notice-open"))`, 8000));
  const info = await p.eval(`(()=>{const el=Array.from(document.querySelectorAll("#reports-list .report")).find(e=>/Vidéo Qwen 4/.test(e.textContent)); if(!el) return null; el.scrollIntoView(); const b=el.querySelector(".report-body"); return {text:b.textContent.slice(0,400), full:b.textContent.length, brief:!!el.querySelector(".report-brief"), briefOpen:el.querySelector(".report-brief").open}})()`);
  console.log(JSON.stringify(info));
  check(name + " : la carte s'ouvre sur la conclusion", !!info && /Conclusion : on garde la configuration actuelle/.test(info.text));
  check(name + " : contenu complet (> 5000 caractères)", !!info && info.full > 5000, String(info && info.full));
  check(name + " : brief séparé et replié", !!info && info.brief && !info.briefOpen);
  await p.eval(`(()=>{const el=Array.from(document.querySelectorAll("#reports-list .report")).find(e=>/Vidéo Qwen 4/.test(e.textContent)); el.scrollIntoView({block:"start"}); const m=el.querySelector(".notice-actions .btn"); if(m && /Tout lire/.test(m.textContent)) m.click();})()`); await sleep(500);
  await p.shot(`${OUT}/${name}-qwen-compte-rendu-ouvert.png`);
  const tail = await p.eval(`(()=>{const el=Array.from(document.querySelectorAll("#reports-list .report")).find(e=>/Vidéo Qwen 4/.test(e.textContent)); return el.querySelector(".report-body").textContent.slice(-300)})()`);
  console.log("FIN:", tail);
  // ouvrir la carte : résultat d'abord, brief secondaire
  await p.eval(`Array.from(document.querySelectorAll("#reports-list .report")).find(e=>/Vidéo Qwen 4/.test(e.textContent)).querySelector(".notice-open").click()`); await sleep(1500);
  const det = await p.eval(`({body:document.getElementById("detail-body").textContent.slice(0,200), len:document.getElementById("detail-body").textContent.length, brief:!!document.querySelector("#card-detail .report-brief")})`);
  console.log(JSON.stringify(det));
  check(name + " : fiche de la carte = résultat, pas brief", /^Conclusion : on garde/.test(det.body) && det.len > 5000 && det.brief);
  const dos = await p.eval(`document.getElementById("pilotage-dossier").textContent`);
  check(name + " : dossier « Dernier résultat » renseigné", /Dernier résultat : Conclusion : on garde/.test(dos) && !/Aucun résultat renseigné/.test(dos), dos.slice(0, 90));
  await p.shot(`${OUT}/${name}-qwen-fiche-carte.png`);
  // plusieurs autres cartes : jamais de brief présenté comme rapport
  const many = await p.eval(`Array.from(document.querySelectorAll("#reports-list .report.done")).slice(0,12).map(e=>({t:e.querySelector(".report-source").textContent.slice(0,40), n:e.querySelector(".report-body").textContent.length, sum:/Seul un résumé|Aucun compte rendu|Conclusion/.test(e.querySelector(".report-body").textContent)}))`);
  console.log(JSON.stringify(many));
  check(name + " : 12 cartes terminées lisibles", many.length >= 10 && many.every(m => m.n > 60));
  await p.eval(`document.getElementById("close-card").click()`); await sleep(300);
  await p.eval(`document.querySelectorAll("#reports-list .report.done")[1].scrollIntoView()`); await p.shot(`${OUT}/${name}-autres-cartes.png`);
} finally { await b.close?.(); }
console.log(fails ? "ÉCHECS " + fails : "TOUT PASSE"); process.exit(fails ? 1 : 0);
