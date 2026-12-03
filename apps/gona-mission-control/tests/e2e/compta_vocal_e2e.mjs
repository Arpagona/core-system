// Devis par commande vocale : l'agent (CLI mc_compta.py, jeton de service) prépare, l'onglet Compta l'affiche tout seul,
// corrections, validation humaine au clic. Banc jetable, données [DEMO] uniquement. Rien n'est envoyé.
// Usage : TOKEN=<jeton> GONA=http://127.0.0.1:8731 PORT=8731 VP=desktop|mobile node compta_vocal_e2e.mjs <dossier captures>
import { launch, newPage, sleep } from "./cdp.mjs";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8731", TOKEN = process.env.TOKEN, PORT = process.env.PORT || "8731";
const name = process.env.VP || "desktop";
const vp = name === "mobile" ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 };
const MC = resolve(dirname(fileURLToPath(import.meta.url)), "../../mc_compta.py");
const agent = (...args) => {   // l'agent : jeton de service, sans cookie de navigateur
  let out; try { out = execFileSync("python3", [MC, ...args], { env: Object.assign({}, process.env, { GONA_MC_TOKEN_FILE: process.env.TOKEN_FILE, GONA_MC_PORT: PORT, GONA_MC_PROFILE: process.env.TMPDIR || "/tmp" }), encoding: "utf8" }); }
  catch (e) { out = e.stdout || "{}"; }
  return JSON.parse(out.trim().split("\n").pop());
};
const b = await launch(9371 + (name === "mobile" ? 1 : 0));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
try {
  const p = await newPage(b.port, vp);
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 8000));
  const api = (path, body) => p.eval(`fetch(${JSON.stringify(path)}, {method: ${body ? '"POST"' : '"GET"'}, headers: {"X-Gona": "1", "Content-Type": "application/json"}, body: ${body ? JSON.stringify(JSON.stringify(body)) : "undefined"}}).then(r => r.json())`);
  const click = (txt, sel = "button, a") => p.eval(`(() => { const e = [...document.querySelectorAll(${JSON.stringify(sel)})].filter(x => x.offsetParent !== null).find(x => x.textContent.trim().startsWith(${JSON.stringify(txt)})); if (!e) return false; e.click(); return true; })()`);
  const shot = async (n, h) => { await p.cmd("Emulation.setDeviceMetricsOverride", { width: vp.width, height: h || (vp.mobile ? 2400 : 1300), deviceScaleFactor: vp.mobile ? 2 : 1, mobile: !!vp.mobile }); await sleep(500); await p.shot(`${OUT}/${name}-vocal-${n}.png`); };
  const root = () => p.eval(`document.getElementById("compta-root").innerText`);
  if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`);
  await p.eval(`document.querySelector('.tab[data-view="compta"]').click()`);
  check(name + " : vue Compta rendue", await p.waitFor(`document.querySelectorAll("#compta-root .cp-ent").length === 2`, 8000));
  await p.eval(`document.getElementById("compta-demo").click()`);
  await p.waitFor(`document.querySelector("#compta-root .cp-banner.demo")`, 5000);
  await click("Charger la démo");
  check(name + " : démo chargée", await p.waitFor(`document.querySelectorAll("#compta-root .cp-kpi").length === 4`, 8000));
  await api("/api/compta/lab3d/client", { name: "[DEMO] Camille Durand", kind: "particulier", ville: "Cognac", demo: true });   // homonyme volontaire
  check(name + " : aucun panneau « à valider » au départ", await p.eval(`!document.querySelector("#compta-root .cp-prep")`));

  // 1. homonyme et client absent : l'agent doit poser la question, rien n'est créé
  const q1 = agent("devis-vocal", "lab3d", "--demo", "--client", "Camille Durand", "--montant", "300", "--prestation", "Scan 3D");
  check(name + " : homonyme → question", q1.statut === "question" && q1.question === "homonyme" && q1.candidats.length === 2, q1.message);
  const q2 = agent("devis-vocal", "lab3d", "--demo", "--client", "Zorglub Industries", "--montant", "300", "--prestation", "Scan 3D");
  check(name + " : client absent → question", q2.statut === "question" && q2.question === "client_absent", q2.message);
  check(name + " : toujours aucun brouillon", await p.eval(`!document.querySelector("#compta-root .cp-prep")`));

  // 2. brouillon (client trouvé sans ambiguïté) : il apparaît tout seul dans l'onglet
  const r = agent("devis-vocal", "lab3d", "--demo", "--client", "atelier martin", "--montant", "300", "--prestation", "[DEMO] Scan 3D de pièces mécaniques", "--phrase", "prépare-moi un devis de 300 euros pour un scan 3D chez Atelier Martin");
  check(name + " : brouillon prêt", r.statut === "brouillon_pret" && r.id > 0, r.a_dit);
  check(name + " : le devis s'affiche sans clic", await p.waitFor(`document.querySelector("#compta-root .cp-prep-card[data-id='${r.id}']")`, 12000));
  const txt1 = await root();
  check(name + " : client, prestation et 300 € visibles", txt1.includes("Atelier Martin") && txt1.includes("Scan 3D de pièces") && txt1.includes("300,00"));
  check(name + " : « à valider » + hypothèse de délai", txt1.includes("À valider") && txt1.includes("Délai"));
  await shot("1-brouillon");

  // 3. corrections vocales
  const c1 = agent("devis-corriger", "lab3d", String(r.id), "--montant", "350", "--delai", "deux semaines après acceptation");
  check(name + " : correction appliquée", c1.statut === "corrige" && c1.total.includes("350,00"), (c1.modifications || []).join(" ; "));
  check(name + " : l'aperçu se met à jour", await p.waitFor(`document.querySelector("#compta-root .cp-prep-card").innerText.includes("350,00") && document.querySelector("#compta-root .cp-prep-card").innerText.includes("deux semaines")`, 12000));
  const c2 = agent("devis-corriger", "lab3d", String(r.id), "--ajouter", "[DEMO] Déplacement:1:40", "--remise-pct", "10", "--ligne", "1");
  check(name + " : ligne ajoutée + remise", c2.statut === "corrige" && c2.lignes.length === 2, c2.total);
  await p.waitFor(`document.querySelector("#compta-root .cp-prep-card").innerText.includes("Déplacement")`, 12000);
  await shot("2-corrige");

  // 4. validation : refusée à l'agent, donnée par le clic de Thibaud
  const refus = await (async () => { const { request } = await import("node:http"); const tok = (await import("node:fs")).readFileSync(process.env.TOKEN_FILE, "utf8").trim();
    return await new Promise((ok) => { const q = request({ host: "127.0.0.1", port: PORT, path: "/api/compta/lab3d/devis_valider", method: "POST", headers: { "X-MC-Token": tok, "X-Gona": "1", "Content-Type": "application/json" } }, (res) => { res.resume(); ok(res.statusCode); }); q.end(JSON.stringify({ id: r.id })); }); })();
  check(name + " : validation refusée à l'agent (403)", refus === 403, String(refus));
  const avant = await api("/api/compta/lab3d/doc/" + r.id);
  check(name + " : toujours brouillon, sans numéro, non envoyé", avant.status === "brouillon" && !avant.number && avant.prep === "a_valider" && !avant.envoye_au_client);
  check(name + " : bouton Valider présent", await click("Valider ce devis"));
  await p.waitFor(`document.getElementById("compta-dialog").open`, 3000);
  await shot("3-confirmation", vp.mobile ? 1800 : 1000);
  await p.eval(`(() => { const d = document.getElementById("compta-dialog"); [...d.querySelectorAll("button")].find(x => x.textContent.trim() === "Valider").click(); })()`);
  check(name + " : devis validé par le clic", await p.waitFor(`document.querySelector("#compta-root .cp-prep-card[data-prep='valide']")`, 8000));
  const apres = await api("/api/compta/lab3d/doc/" + r.id);
  check(name + " : prep=valide, toujours sans numéro ni envoi", apres.prep === "valide" && apres.status === "brouillon" && !apres.number && !apres.envoye_au_client);
  await shot("4-valide");

  // 5. une correction après validation l'annule ; aperçu PDF disponible
  const c3 = agent("devis-corriger", "lab3d", String(r.id), "--validite-jours", "45");
  check(name + " : correction après validation → à revalider", c3.validation_annulee === true);
  const pdf = await p.eval(`fetch("/api/compta/lab3d/pdf/${r.id}").then(r => r.arrayBuffer()).then(b => String.fromCharCode(...new Uint8Array(b).slice(0, 5)))`);
  check(name + " : aperçu PDF", pdf === "%PDF-", pdf);
  // 6. cloisonnement
  const arp = await api("/api/compta/arpagona?demo=1");
  check(name + " : ARPAGONA ne voit rien", (arp.a_valider || []).length === 0 && !JSON.stringify(arp).includes("Atelier Martin"));
} catch (e) { console.log("FAIL exception", e.message); fails++; }
await b.close();
console.log(fails ? "ÉCHEC " + fails : "TOUT PASSE");
process.exit(fails ? 1 : 0);
