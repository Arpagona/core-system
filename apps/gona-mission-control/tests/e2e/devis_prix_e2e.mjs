// « À toi » : prix d'un devis choisi dans un QCM (phase 1 : choix recommandé ; phase 2 : « Changer le prix » ; phase 3 : montant libre).
// Banc isolé lancé par devis_prix_banc.py (données [DEMO], brouillon de mail = fichier .eml, aucun envoi, aucune boîte touchée).
// Usage : TOKEN=<jeton> GONA=http://127.0.0.1:8761 VP=desktop|mobile PHASE=1|2|3 node devis_prix_e2e.mjs <dossier captures>
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA, TOKEN = process.env.TOKEN, name = process.env.VP || "desktop", PHASE = process.env.PHASE || "1";
const VPS = { desktop: { width: 1440, height: 900 }, mobile: { width: 390, height: 844, mobile: true } };
const b = await launch(Number(process.env.CDP_PORT || 9382));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
try {
  const p = await newPage(b.port, VPS[name]);
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 8000));
  if (VPS[name].mobile) await p.eval(`document.getElementById("nav-toggle") && document.getElementById("nav-toggle").click()`);
  await p.eval(`document.querySelector('.tab[data-view="pdca"]').click()`);
  check(name + " : question de prix affichée", await p.waitFor(`!!document.querySelector("#atoi-qcm .atoi-qcm-carte")`, 8000));
  const carte = JSON.parse(await p.eval(`JSON.stringify({q: document.querySelector("#atoi-qcm .atoi-qtexte").textContent, aide: (document.querySelector("#atoi-qcm .atoi-qaide")||{}).textContent||"", choix: [...document.querySelectorAll("#atoi-qcm .atoi-choix")].map(x => ({t: x.textContent, reco: x.classList.contains("reco"), h: x.getBoundingClientRect().height})), ws: getComputedStyle(document.querySelector("#atoi-qcm .atoi-qaide")||document.body).whiteSpace})`));
  await p.eval(`document.getElementById("atoi-qcm").scrollIntoView()`);
  await p.shot(`${OUT}/${name}-phase${PHASE}.png`);
  if (PHASE === "1" || PHASE === "3") {
    check(name + " : question du dossier, avec le nom du client", /Quel prix pour le devis de (Hugo Lapouge|Camille Banc)/.test(carte.q), carte.q);
    check(name + " : estimation signalée conditionnelle, port distinct, rien d'envoyé", /CONDITIONNELLE/.test(carte.aide) && /Port facturé à part/.test(carte.aide) && /Rien n'est envoyé/.test(carte.aide));
    check(name + " : aide sur plusieurs lignes lisibles (pre-line)", carte.ws === "pre-line");
    check(name + " : 5 choix, recommandé en premier, HT explicite, « Autre montant » en dernier", carte.choix.length === 5 && carte.choix[0].reco && /HT/.test(carte.choix[0].t) && /Autre montant/.test(carte.choix[4].t), carte.choix.map(c => c.t).join(" | "));
    check(name + " : boutons ≥ 44 px", carte.choix.every(c => c.h >= 43.5));
    check(name + " : pas de débordement horizontal", await p.eval(`document.documentElement.scrollWidth <= window.innerWidth + 1`));
    check(name + " : aucune valeur interne exposée au navigateur", !/"ht"|other_re|devis_prix/.test(await p.eval(`fetch("/api/qcm").then(r => r.text())`)));
  }
  if (PHASE === "1") {
    await p.eval(`document.querySelector("#atoi-qcm .atoi-choix.reco").click()`);
    await sleep(1500); await p.shot(`${OUT}/${name}-apres-clic.png`);
    check(name + " : enregistré, documents en mise à jour", await p.waitFor(`/Enregistré/.test([...document.querySelectorAll("#atoi-qcm .atoi-qok")].map(x => x.textContent).join(" "))`, 40000));
  }
  if (PHASE === "2") {
    check(name + " : question de suite (brouillon prêt, rien envoyé)", /brouillon de mail prêt/.test(carte.q) && /Rien n'est envoyé/.test(carte.aide), carte.q);
    check(name + " : suite = envoyer moi-même / changer le prix / pas maintenant", carte.choix.length === 3 && /moi-même/.test(carte.choix[0].t) && /Changer le prix/.test(carte.choix[1].t));
    await p.eval(`[...document.querySelectorAll("#atoi-qcm .atoi-choix")].find(x => /Changer le prix/.test(x.textContent)).click()`);
    check(name + " : choix enregistré", await p.waitFor(`/Enregistré/.test([...document.querySelectorAll("#atoi-qcm .atoi-qok")].map(x => x.textContent).join(" "))`, 40000));
  }
  if (PHASE === "3") {
    check(name + " : nouveau lot de prix (nouveau prix)", /nouveau prix/.test(await p.eval(`document.querySelector("#atoi-qcm .atoi-quoi").textContent`)));
    await p.eval(`document.querySelector('#atoi-qcm .atoi-choix[data-choice="autre"]').click()`);
    await p.eval(`(() => { const i = document.querySelector("#atoi-qcm .atoi-qcm-autre input"); i.value = "950"; i.form.requestSubmit(); })()`);
    await sleep(700);
    check(name + " : montant libre sans HT/TTC refusé (régime assujetti)", (await p.eval(`document.querySelector("#atoi-qcm .atoi-erreur").textContent`)).length > 3);
    await p.shot(`${OUT}/${name}-phase3-refus.png`);
    await p.eval(`(() => { const i = document.querySelector("#atoi-qcm .atoi-qcm-autre input"); i.value = "900 HT"; i.form.requestSubmit(); })()`);
    check(name + " : « 900 HT » accepté", await p.waitFor(`/Enregistré/.test([...document.querySelectorAll("#atoi-qcm .atoi-qok")].map(x => x.textContent).join(" "))`, 40000));
  }
  check(name + " : aucune erreur console", p.consoleErrors().length === 0, p.consoleErrors().join("|").slice(0, 200));
} finally { b.close(); }
console.log(fails ? fails + " échec(s)" : "tout est vert");
process.exit(fails ? 1 : 0);
