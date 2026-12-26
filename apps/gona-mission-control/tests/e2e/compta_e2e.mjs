// Onglet Compta : parcours réel dans le navigateur (devis → facture numérotée → PDF → paiement → avoir), démo, cloisonnement.
// Banc : serveur MC temporaire (dossier compta jetable). Données fictives uniquement.
// Usage : TOKEN=<jeton> GONA=http://127.0.0.1:8731 VP=desktop|mobile node compta_e2e.mjs <dossier captures>
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8731", TOKEN = process.env.TOKEN;
const name = process.env.VP || "desktop";
const vp = name === "mobile" ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 };
const b = await launch(9361 + (name === "mobile" ? 1 : 0));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
try {
  const p = await newPage(b.port, vp);
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 8000));
  check(name + " : onglet Compta visible", await p.eval(`!document.querySelector('.tab[data-view="compta"]').hidden`));
  const api = (path, body) => p.eval(`fetch(${JSON.stringify(path)}, {method: ${body ? '"POST"' : '"GET"'}, headers: {"X-Gona": "1", "Content-Type": "application/json"}, body: ${body ? JSON.stringify(JSON.stringify(body)) : "undefined"}}).then(r => r.json())`);
  const click = (txt, sel = "button, a") => p.eval(`(() => { const e = [...document.querySelectorAll(${JSON.stringify(sel)})].filter(x => x.offsetParent !== null).find(x => x.textContent.trim().startsWith(${JSON.stringify(txt)})); if (!e) return false; e.click(); return true; })()`);
  const shot = async (n, h) => { await p.cmd("Emulation.setDeviceMetricsOverride", { width: vp.width, height: h || (vp.mobile ? 2600 : 1500), deviceScaleFactor: vp.mobile ? 2 : 1, mobile: !!vp.mobile }); await sleep(500); await p.shot(`${OUT}/${name}-compta-${n}.png`); };
  const txt = () => p.eval(`document.getElementById("compta-root").innerText + " " + (document.getElementById("compta-dialog").open ? document.getElementById("compta-dialog").innerText : "")`);
  if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`);
  await p.eval(`document.querySelector('.tab[data-view="compta"]').click()`);
  check(name + " : vue Compta rendue", await p.waitFor(`document.querySelectorAll("#compta-root .cp-ent").length === 2`, 8000));
  check(name + " : deux entités séparées", (await txt()).includes("LAB3D") && (await txt()).includes("ARPAGONA"));
  check(name + " : bandeau « profil à compléter »", (await txt()).includes("Profil d'émetteur à compléter"));
  await shot("1-vide");
  // Démo
  await p.eval(`document.getElementById("compta-demo").click()`);
  await p.waitFor(`document.querySelector("#compta-root .cp-banner.demo")`, 5000);
  await click("Charger la démo");
  check(name + " : démo chargée, KPI + relances", await p.waitFor(`document.querySelectorAll("#compta-root .cp-kpi").length === 4 && document.querySelectorAll("#compta-root .cp-rel").length >= 1`, 8000));
  const rouge = await p.eval(`document.querySelectorAll('#compta-root .cp-rel[data-urgence="rouge"], #compta-root .cp-rel[data-urgence="orange"]').length`);
  check(name + " : relances rouge/orange présentes", rouge >= 1, String(rouge));
  check(name + " : marquage [DEMO]", (await txt()).includes("[DEMO]"));
  await shot("2-demo-tableau");
  await click("Factures", ".cp-sub");
  await sleep(500);
  await shot("3-demo-factures");
  // Cloisonnement : ARPAGONA n'a rien de la démo LAB3D
  await p.eval(`document.querySelector('.cp-ent[data-entite="arpagona"]').click()`);
  await sleep(900);
  check(name + " : ARPAGONA sans pièce de LAB3D", !(await txt()).includes("DEMO-FA-") && await p.eval(`document.querySelectorAll("#compta-root .cp-row").length === 0`));
  await p.eval(`document.querySelector('.cp-ent[data-entite="lab3d"]').click()`); await sleep(700);
  await p.eval(`document.getElementById("compta-demo").click()`); await sleep(900);
  // Profil fictif (le banc n'a aucune donnée réelle)
  const pr = await api("/api/compta/lab3d/profil", { forme: "ei", nom: "Jeanne Exemple", nom_commercial: "LAB3D (banc)", siren: "123456782", adresse: "1 rue du Banc", cp: "16000", ville: "Angoulême", tva_regime: "assujetti", tva_intra: "FR11123456782", email: "banc@example.invalid" });
  const cf = await api("/api/compta/lab3d/profil_confirmer", {});
  check(name + " : profil fictif confirmé", !pr.error && !cf.error, JSON.stringify(cf.error || ""));
  await p.eval(`document.querySelector('.cp-ent[data-entite="arpagona"]').click()`); await sleep(500);
  await p.eval(`document.querySelector('.cp-ent[data-entite="lab3d"]').click()`);
  await p.waitFor(`!document.querySelector("#compta-root .cp-banner.warn")`, 5000);
  check(name + " : bandeau disparu", await p.eval(`!document.querySelector("#compta-root .cp-banner.warn")`));
  // Client via UI
  await click("Clients", ".cp-sub"); await sleep(300);
  await click("+ Nouveau client");
  await p.waitFor(`document.getElementById("compta-dialog").open`, 3000);
  await p.eval(`(() => { const set = (i, v) => { const e = document.querySelectorAll("#compta-dialog .cp-form input")[i]; e.value = v; e.dispatchEvent(new Event("input", {bubbles: true})); };
    set(0, "Atelier Exemple SARL"); set(1, "552100554"); set(2, ""); set(3, "12 rue des Essais"); set(4, "16000"); set(5, "Angoulême"); set(6, "achats@example.invalid"); })()`);
  await shot("4-client-form", vp.mobile ? 1800 : 1000);
  await click("Enregistrer");
  check(name + " : client créé", await p.waitFor(`document.getElementById("compta-root").innerText.includes("Atelier Exemple SARL")`, 5000));
  // Devis via UI
  await click("Devis", ".cp-sub"); await sleep(300);
  await click("+ Nouveau devis");
  await p.waitFor(`document.getElementById("compta-dialog").open`, 3000);
  await p.eval(`(() => { const d = document.getElementById("compta-dialog"); const sel = d.querySelector("select"); sel.value = sel.options[1].value;
    const f = (sel2, v) => { const e = d.querySelector(sel2); e.value = v; e.dispatchEvent(new Event("input", {bubbles: true})); };
    const dates = d.querySelectorAll('input[type=date]'); dates[0].value = "2027-01-15"; d.querySelectorAll(".cp-form > label.cp-field input[type=text]")[0].value = "3 semaines après acceptation";
    const ls = d.querySelectorAll(".cp-lines tr:nth-child(2) input"); const w = (i, v) => { ls[i].value = v; ls[i].dispatchEvent(new Event("input", {bubbles: true})); };
    w(0, "Scan 3D et modèle numérique d'une pièce"); w(1, "1"); w(2, "forfait"); w(3, "450"); })()`);
  await shot("5-devis-editeur", vp.mobile ? 2200 : 1200);
  await click("Enregistrer le brouillon");
  check(name + " : devis brouillon créé (sans numéro)", await p.waitFor(`document.getElementById("compta-dialog").open && document.getElementById("compta-dialog").innerText.includes("brouillon #")`, 5000));
  await shot("6-devis-brouillon", vp.mobile ? 1800 : 1000);
  await click("Marquer comme envoyé"); await sleep(400); await click("Marquer envoyé");
  check(name + " : devis numéroté à l'envoi", await p.waitFor(`document.getElementById("compta-root").innerText.includes("DE-L3D-2026-0001")`, 6000));
  await click("Ouvrir", ".cp-row button"); await p.waitFor(`document.getElementById("compta-dialog").open`, 3000);
  await click("Accepté"); await sleep(700);
  await click("Ouvrir", ".cp-row button"); await p.waitFor(`document.getElementById("compta-dialog").open`, 3000);
  check(name + " : bouton Convertir offert", await p.eval(`[...document.querySelectorAll("#compta-dialog button")].some(x => x.textContent.startsWith("Convertir"))`));
  await click("Convertir en facture");
  check(name + " : facture brouillon issue du devis", await p.waitFor(`document.getElementById("compta-dialog").open && /Facture .brouillon/.test(document.getElementById("compta-dialog").innerText)`, 6000));
  await click("Émettre la facture"); await sleep(400); await click("Émettre", ".cp-dialog button");
  check(name + " : facture numérotée FA-L3D-2026-0001 et verrouillée", await p.waitFor(`document.getElementById("compta-root").innerText.includes("FA-L3D-2026-0001") && document.querySelector(".cp-lock")`, 6000));
  await click("Factures", ".cp-sub"); await sleep(400);
  await shot("7-facture-emise");
  await click("Ouvrir", ".cp-row button"); await p.waitFor(`document.getElementById("compta-dialog").open`, 3000);
  check(name + " : plus de bouton Modifier ni Supprimer", await p.eval(`![...document.querySelectorAll("#compta-dialog button")].some(x => /^(Modifier|Supprimer)/.test(x.textContent))`));
  await shot("8-facture-detail", vp.mobile ? 2200 : 1100);
  // PDF réel
  const pdf = await p.eval(`fetch("/api/compta/lab3d/pdf/" + (document.querySelector(".cp-row") ? document.querySelector(".cp-row").dataset.id : 0)).then(async r => ({ct: r.headers.get("content-type"), n: (await r.arrayBuffer()).byteLength}))`);
  check(name + " : PDF servi", pdf.ct === "application/pdf" && pdf.n > 1500, JSON.stringify(pdf));
  // Paiement partiel puis solde
  await click("Enregistrer un paiement"); await p.waitFor(`document.getElementById("compta-dialog").innerText.includes("Paiement reçu")`, 3000);
  await p.eval(`(() => { const e = document.querySelector("#compta-dialog .cp-form input"); e.value = "300"; })()`);
  await click("Enregistrer", ".cp-dialog button");
  check(name + " : paiement partiel → impayé réduit", await p.waitFor(`/Partiellement/.test(document.getElementById("compta-root").innerText) || /Impayés/.test(document.getElementById("compta-root").innerText)`, 5000));
  await sleep(500);
  const kp = await p.eval(`document.getElementById("compta-root").querySelector(".cp-kpis").innerText`);
  check(name + " : encaissé 300,00 € affiché", /300,00/.test(kp), kp.replace(/\n/g, " | "));
  await shot("9-apres-paiement");
  // Avoir
  await click("Ouvrir", ".cp-row button"); await p.waitFor(`document.getElementById("compta-dialog").open`, 3000);
  await click("Avoir (correction)"); await p.waitFor(`document.getElementById("compta-dialog").innerText.includes("Motif")`, 3000);
  await p.eval(`(() => { const e = document.querySelector("#compta-dialog .cp-form input"); e.value = "Geste commercial (banc)"; e.dispatchEvent(new Event("input", {bubbles: true})); const s = document.querySelectorAll("#compta-dialog .cp-form select")[0]; s.value = "partiel"; const i = document.querySelectorAll("#compta-dialog .cp-form input"); i[1].value = "Remise"; i[2].value = "50"; })()`);
  await click("Émettre l'avoir");
  check(name + " : avoir AV-L3D-2026-0001", await p.waitFor(`document.getElementById("compta-dialog").open && document.getElementById("compta-dialog").innerText.includes("AV-L3D-2026-0001")`, 6000));
  await shot("10-avoir", vp.mobile ? 2200 : 1100);
  // Contrôle d'intégrité
  await p.eval(`document.getElementById("compta-dialog").close()`);
  await click("Contrôle", ".cp-sub");
  check(name + " : chaîne intacte", await p.waitFor(`document.getElementById("compta-root").innerText.includes("Chaîne intacte")`, 5000));
  await shot("11-controle", vp.mobile ? 1600 : 900);
  const real = await api("/api/compta/lab3d?demo=0");
  check(name + " : base réelle = 3 pièces numérotées, 0 démo", real.docs.filter(d => d.number).length === 3 && real.docs.every(d => !d.demo), real.docs.map(d => d.number).join(","));
  const arp = await api("/api/compta/arpagona?demo=0");
  check(name + " : ARPAGONA toujours vide", arp.docs.length === 0 && arp.clients.length === 0);
} finally { b.close(); }
console.log(fails ? `${fails} ÉCHEC(S)` : "TOUT PASSE");
process.exit(fails ? 1 : 0);
