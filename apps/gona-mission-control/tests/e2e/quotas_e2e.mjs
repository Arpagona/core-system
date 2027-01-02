// Jauges de quotas OpenAI et OpenCode dans le menu : bureau 1440×900, mobile 390×844 (menu ☰). Compare l'affichage à la VÉRITÉ lue
// indépendamment chez les fournisseurs (fichier TRUTH = used_percent/reset_at OpenAI + usage OpenCode), vérifie fraîcheur, panne explicite, accès.
// Usage : BASE=http://127.0.0.1:8771 TOKEN=sandbox-token TRUTH=/chemin/truth.json [PANNE=1] node quotas_e2e.mjs <dossier captures> [prefixe]
import { launch, newPage, sleep } from "./cdp.mjs";
import { mkdirSync, readFileSync } from "node:fs";
const OUT = process.argv[2] || "."; mkdirSync(OUT, { recursive: true });
const PRE = process.argv[3] || "quotas";
const BASE = process.env.BASE || "http://127.0.0.1:8771", TOKEN = process.env.TOKEN || "sandbox-token", PANNE = !!process.env.PANNE;
const T = PANNE ? null : JSON.parse(readFileSync(process.env.TRUTH, "utf8"));
const b = await launch(Number(process.env.CDP_PORT || 9394));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const parisLabel = (epoch) => {   // libellé attendu, calculé ici avec Intl (indépendant du serveur)
  const d = new Date(epoch * 1000), f = o => new Intl.DateTimeFormat("fr-FR", { timeZone: "Europe/Paris", ...o });
  const hm = f({ hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(d);
  const day = f({ year: "numeric", month: "2-digit", day: "2-digit" }).format(d) === f({ year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
  return { hm, day, wd: f({ weekday: "short", day: "numeric", month: "short" }).format(d) };
};
const READ = `(()=>{const box=document.getElementById("quota-box"); if(!box||box.hidden) return null;
  const g=k=>{const e=box.querySelector('.quota-g[data-key="'+k+'"]'); if(!e) return null; const m=e.querySelector('[role=meter]');
    return {text:e.innerText, now:m?+m.getAttribute("aria-valuenow"):null, w:m?e.querySelector(".quota-fill").style.width:null, indispo:e.classList.contains("indispo")};};
  const fr=i=>{const f=box.querySelectorAll(".quota-fresh")[i]; return f?f.innerText:null;};
  return {all:box.innerText, h5:g("5h"), h7:g("7j"), fresh:fr(0), ocRolling:g("rolling"), ocWeekly:g("weekly"),
    ocMonthly:g("monthly"), ocFresh:fr(1), rect:box.getBoundingClientRect().toJSON()};})()`;
try {
  // accès : non authentifié = aucune zone, aucune donnée
  { const p = await newPage(b.port, { width: 1440, height: 900 }); await p.goto(BASE + "/", 1500);
    check("sans session : zone quotas cachée", await p.eval(`document.getElementById("quota-box").hidden`));
    check("sans session : /api/quotas = 401", await p.eval(`fetch("/api/quotas").then(r=>r.status)`) === 401); p.close(); }
  for (const [w, h, mobile, name] of [[1440, 900, false, "bureau"], [390, 844, true, "mobile"]]) {
    const p = await newPage(b.port, { width: w, height: h, mobile });
    await p.goto(BASE + "/?t=" + TOKEN, 2500);
    check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 10000));
    if (mobile) { await p.eval(`document.getElementById("nav-toggle").click()`); await sleep(400); }
    check(name + " : zone quotas visible", await p.waitFor(`(()=>{const b=document.getElementById("quota-box");return b&&!b.hidden&&b.offsetParent!==null&&b.innerText.length>10})()`, 15000));
    const r = await p.eval(READ);
    if (PANNE) {
      check(name + " : panne = « indisponible » explicite, sans pourcentage", r && /indisponible/i.test(r.all) && !/\d+ % restant/.test(r.all), JSON.stringify(r.all));
    } else {
      const want5 = 100 - Math.round(T.primary.used_percent), want7 = 100 - Math.round(T.secondary.used_percent);
      check(name + " : 5 h = " + want5 + " % restant (source)", r.h5 && r.h5.now === want5 && r.h5.text.includes(want5 + " % restant") && r.h5.w === want5 + "%", JSON.stringify(r.h5));
      check(name + " : semaine = " + want7 + " % restant (source)", r.h7 && r.h7.now === want7 && r.h7.text.includes(want7 + " % restant") && r.h7.w === want7 + "%", JSON.stringify(r.h7));
      const l5 = parisLabel(T.primary.reset_at), l7 = parisLabel(T.secondary.reset_at);
      check(name + " : échéance 5 h Paris = " + l5.hm, r.h5.text.includes(l5.hm) && r.h5.text.includes("Paris"), r.h5.text.replace(/\n/g, " | "));
      check(name + " : échéance semaine Paris = " + l7.hm + " (" + l7.wd + ")", r.h7.text.includes(l7.hm) && (l7.day || r.h7.text.toLowerCase().includes(String(new Date(T.secondary.reset_at * 1000).toLocaleString("fr-FR", { timeZone: "Europe/Paris", day: "numeric" })))), r.h7.text.replace(/\n/g, " | "));
      check(name + " : fraîcheur affichée", /Mesuré (à l’instant|il y a)/.test(r.fresh || ""), r.fresh);
      if (T.opencode) {
        for (const [k, src, txt] of [["ocRolling", T.opencode.rolling, "5 h"], ["ocWeekly", T.opencode.weekly, "semaine"], ["ocMonthly", T.opencode.monthly, "mois"]]) {
          const want = 100 - Math.round(src.percent), g = r[k];
          check(name + " : OpenCode " + txt + " = " + want + " % restant (source)", g && g.now === want && g.text.includes(want + " % restant") && g.w === want + "%", JSON.stringify(g));
        }
        const ocl = parisLabel(Date.parse(T.opencode.rolling.resetsAt) / 1000);
        check(name + " : OpenCode échéance 5 h Paris = " + ocl.hm, r.ocRolling.text.includes(ocl.hm) && r.ocRolling.text.includes("Paris"), r.ocRolling.text.replace(/\n/g, " | "));
        check(name + " : OpenCode fraîcheur affichée", /Mesuré (à l’instant|il y a)/.test(r.ocFresh || ""), r.ocFresh);
      }
    }
    check(name + " : aucun secret affiché", !/eyJ|Bearer|sk-|@/.test(r.all));
    const rc = r.rect; check(name + " : jauges dans l'écran (largeur)", rc.left >= 0 && rc.right <= w, JSON.stringify([rc.left, rc.right]));
    check(name + " : aucune erreur console", p.consoleErrors().length === 0, p.consoleErrors().join(" ; "));
    await p.eval(`document.getElementById("quota-box").scrollIntoView({block:"center"})`); await sleep(300);
    await p.shot(`${OUT}/${PRE}-${name}.png`);
    if (!PANNE) {   // actualiser : cible tactile ≥ 32 px et relecture sans erreur
      const rb = await p.eval(`(()=>{const e=document.querySelector(".quota-refresh").getBoundingClientRect();return [e.width,e.height]})()`);
      check(name + " : bouton ↻ ≥ 32 px", rb[0] >= 32 && rb[1] >= 32, JSON.stringify(rb));
      await p.eval(`document.querySelector(".quota-refresh").click()`); await sleep(1500);
      const r2 = await p.eval(READ); check(name + " : ↻ relit sans perdre les jauges", r2 && r2.h5 && r2.h7 && !r2.h5.indispo && (!T.opencode || (r2.ocRolling && r2.ocWeekly && r2.ocMonthly)));
    }
    p.close();
  }
} finally { b.close(); }
console.log(fails ? `${fails} ÉCHEC(S)` : "TOUT PASSE"); process.exit(fails ? 1 : 0);
