// Comptes rendus lisibles (règle Thibaud 24/12/2026) : le média pertinent en TÊTE (vidéo qui se lit vraiment, ou
// image agrandissable), puis le résultat en français simple. Règle « À toi » (24/12/2026) : AUCUNE question dans un
// compte rendu — seulement un statut neutre (« Une question t'attend dans À toi ») avec le lien vers « À toi ».
// Aucun rapport technique, aucun identifiant, aucun chemin affiché.
// Usage : GONA=http://127.0.0.1:8731 TOKEN=sandbox-token TASK=t_… TITLE="…" VP=desktop|mobile node comptes_rendus_lisibles_e2e.mjs <dossier>
// Lecture seule : aucun message envoyé, aucune carte modifiée.
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".", BASE = process.env.GONA, TOKEN = process.env.TOKEN || "sandbox-token";
const TASK = process.env.TASK, TITLE = process.env.TITLE || TASK;
const name = process.env.VP || "desktop", EXPECT = process.env.MEDIA || "video";
const vp = name === "mobile" ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 };
const b = await launch(9360); let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
// Ordre des blocs et géométrie : média, question, texte en clair
const order = sel => `(()=>{const box=document.querySelector(${JSON.stringify(sel)}); if(!box) return null;
  const top = el => el ? Math.round(el.getBoundingClientRect().top) : -1;
  const media = box.querySelector(".report-media"), q = box.querySelector(".rd"), txt = box.querySelector(".report-en-clair");
  const v = box.querySelector("video"), img = box.querySelector(".report-media img");
  return {media:top(media), q:top(q), txtTop:top(txt), hasVideo:!!v, hasImg:!!img,
    src:(v||img)?.getAttribute("src")||"", poster:v?v.getAttribute("poster"):null,
    controls:v?!!v.controls:null, inline:v?v.playsInline:null,
    vw:v?v.videoWidth:0, vh:v?v.videoHeight:0, rs:v?v.readyState:-1, dur:v?+(v.duration||0).toFixed(2):0,
    txt:txt?txt.textContent.trim():"", qtext:q?(q.querySelector(".rd-qt")||{}).textContent||"":"",
    rd:q?q.textContent.replace(/\\s+/g," ").trim().slice(0,200):"",
    atoiBtns:q?[...q.querySelectorAll("button")].map(b=>b.textContent.trim()).filter(x=>/À toi/.test(x)):[],
    btns:q?[...q.querySelectorAll(".rd-btn")].map(b=>b.textContent.trim()):[],
    reco:q?!!q.querySelector(".rd-reco"):false,
    full:box.querySelectorAll(".report-full, #report-full-details, .report-tech, .report-conclusion").length,
    raw:box.textContent};})()`;
const noJargon = s => !/\/home\/|~\/|\bsha\b|t_[0-9a-f]{8}|##\s|\bMEDIA:|\bQGL\b|\breg_drive|→|\b\d+[,.]\d+\s*\/\s*10\b|\bjury\b/i.test(s);
const verdict = (label, m, maxTop) => {
  check(label + " : média affiché", !!m && (EXPECT === "video" ? m.hasVideo : m.hasImg), m ? (m.hasVideo ? "vidéo" : m.hasImg ? "image" : "aucun") : "bloc absent");
  if (!m) return;
  check(label + " : média EN PREMIER (avant statut et texte)", m.media >= 0 && (m.q < 0 || m.media < m.q) && (m.txtTop < 0 || m.media < m.txtTop), `media ${m.media} · statut ${m.q} · texte ${m.txtTop}`);
  check(label + " : statut neutre lisible avant toute coupure (s'il y en a un)", m.q < 0 || (m.q >= 0 && m.q < maxTop), `haut ${m.q} < ${maxTop}`);
  check(label + " : texte en clair présent, sans jargon", m.txtTop >= 0 && m.txt.length > 20 && noJargon(m.txt), JSON.stringify(m.txt.slice(0, 90)));
  check(label + " : aucun rapport technique affiché", m.full === 0, String(m.full));
  check(label + " : aucun identifiant ni chemin dans la tuile", !/t_[0-9a-f]{8}|\/home\/|~\/Bureau|\.mp4\b/.test(m.raw.replace(/\bENT-P1\b/g, "")));
  check(label + " : URL sans chemin de fichier", EXPECT === "video" ? /^\/api\/report-media\?task=t_[0-9a-f]+&k=[0-9a-f]{12}$/.test(m.src) : /^\/api\/report-image\?task=t_[0-9a-f]+&k=[0-9a-f]{12}$/.test(m.src), m.src);
  if (EXPECT === "video" && m.hasVideo) {
    check(label + " : lecteur intégré (controls, lecture dans la page)", m.controls && m.inline);
    check(label + " : vidéo chargée et décodable", m.vw > 0 && m.vh > 0 && m.rs >= 1, `${m.vw}x${m.vh} ready ${m.rs} durée ${m.dur}s`);
    check(label + " : affiche du lecteur", !!m.poster && /^\/api\/report-image\?task=/.test(m.poster));
  }
  if (m.q >= 0) {
    check(label + " : aucune question dans le compte rendu", !m.qtext && m.btns.length === 0 && !/Oui|Non/.test(m.rd), JSON.stringify(m.rd));
    check(label + " : statut neutre + lien vers À toi", /dans À toi/.test(m.rd) && (m.atoiBtns.length > 0 || /Décision prise dans À toi/.test(m.rd)), (m.atoiBtns.join(" | ") || m.rd).slice(0, 90));
  }
};
try {
  const p = await newPage(b.port, vp);
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  await p.goto(BASE + "/", 2500);
  const open = async view => { if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`); await p.eval(`document.querySelector('.tab[data-view="${view}"]').click()`); await sleep(900); };
  await open("reports");
  await p.eval(`document.querySelector('#reports-filters [data-kind="kanban"]').click()`); await sleep(1500);
  const tile = `Array.from(document.querySelectorAll("#reports-list .report")).find(e=>e.textContent.includes(${JSON.stringify(TITLE)}))`;
  check(name + " : tuile du compte rendu présente", await p.waitFor(`!!(${tile})`, 12000));
  await p.eval(`(${tile}).setAttribute("data-e2e","1")`);
  await p.eval(`(${tile}).scrollIntoView({block:"start"})`); await sleep(1500);
  verdict(name + " tuile", await p.eval(order('#reports-list [data-e2e="1"]')), vp.height);
  await p.shot(`${OUT}/${name}-tuile-haut.png`);
  if (EXPECT === "video") {   // lecture réelle : le temps avance
    const played = await p.eval(`(async()=>{const v=document.querySelector('#reports-list [data-e2e="1"] video'); if(!v) return {ok:false};
      try{ await v.play(); }catch(e){ return {ok:false, err:String(e)}; } await new Promise(r=>setTimeout(r,900));
      const t=v.currentTime; v.pause(); return {ok:t>0.15, t:+t.toFixed(2), err:v.error?v.error.code:0};})()`);
    check(name + " tuile : la vidéo se lit vraiment (temps qui avance)", played.ok && played.err === 0, JSON.stringify(played));
    await p.eval(`(()=>{const v=document.querySelector('#reports-list [data-e2e="1"] video'); if(v){v.currentTime=1.2; v.pause();}})()`); await sleep(500);
    await p.shot(`${OUT}/${name}-tuile-video.png`);
  }
  // fiche de la carte : même ordre, même propreté
  await p.eval(`(()=>{const t=document.querySelector('#reports-list [data-e2e="1"]'); const b=[...t.querySelectorAll("button")].find(x=>/Ouvrir la fiche/.test(x.textContent)); b.click();})()`);
  await p.waitFor(`!!document.querySelector("#report-main")`, 8000); await sleep(1200);
  verdict(name + " fiche", await p.eval(order("#report-main")), vp.height);
  await p.shot(`${OUT}/${name}-fiche-haut.png`);
  await p.eval(`document.getElementById("close-card").click()`); await sleep(400);
  // comptes rendus sans média : texte court seul, aucun bloc média vide, aucune illustration inventée
  const sans = await p.eval(`(()=>{const all=[...document.querySelectorAll("#reports-list .report.done")];
    const noMedia=all.filter(e=>!e.querySelector(".report-media"));
    return {all:all.length, noMedia:noMedia.length, broken:noMedia.filter(e=>e.querySelector("img,video")).length,
            vide:noMedia.filter(e=>!e.querySelector(".report-en-clair")&&!e.querySelector(".report-note")).length};})()`);
  check(name + " : sans média, texte seul (aucun bloc vide, aucune image inventée)", sans.broken === 0 && sans.vide === 0, JSON.stringify(sans));
  const errs = p.consoleErrors().filter(e => !/favicon|Failed to load resource.*(401|404)/.test(e));
  check(name + " : aucune erreur JS", errs.length === 0, errs.slice(0, 2).join(" | "));
} finally { await b.close?.(); }
console.log(fails ? "ÉCHECS " + fails : "TOUT PASSE"); process.exit(fails ? 1 : 0);
