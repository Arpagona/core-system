// Onglet Marché : parcours réel dans Chrome (5 sections, détail, laboratoire, absence de débordement, aucune erreur console).
// Banc : serveur local avec GONA_MC_MARCHE=1 et MARCHE_ROOT (base réelle en lecture ; le test n'écrit rien sauf demande REAL_WRITE).
// Usage : TOKEN=sandbox-token GONA=http://127.0.0.1:8795 VP=desktop|mobile node marche_e2e.mjs <dossier captures>
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8795", TOKEN = process.env.TOKEN || "sandbox-token";
const name = process.env.VP || "desktop";
const vp = name === "mobile" ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 };
const b = await launch(9391 + (name === "mobile" ? 1 : 0));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
try {
  const p = await newPage(b.port, vp);
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 8000));
  check(name + " : onglet Marché visible", await p.eval(`!document.querySelector('.tab[data-view="marche"]').hidden`));
  if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`);
  await p.eval(`document.querySelector('.tab[data-view="marche"]').click()`);
  check(name + " : vue rendue", await p.waitFor(`document.querySelectorAll("#marche-root .mk-card").length >= 4`, 10000));
  const shot = async (n, h) => { await p.cmd("Emulation.setDeviceMetricsOverride", { width: vp.width, height: h || (vp.mobile ? 3000 : 1800), deviceScaleFactor: vp.mobile ? 2 : 1, mobile: !!vp.mobile }); await sleep(300); await p.shot(`${OUT}/${name}-${n}.png`, false); await p.cmd("Emulation.setDeviceMetricsOverride", { width: vp.width, height: vp.height, deviceScaleFactor: vp.mobile ? 2 : 1, mobile: !!vp.mobile }); };
  const sect = async (label) => { await p.eval(`[...document.querySelectorAll("#marche-root .mk-nav .chip")].find(x => x.textContent === ${JSON.stringify(label)}).click()`); await sleep(400); };
  const noOverflow = async (k) => check(name + " : pas de débordement horizontal · " + k, await p.eval(`document.documentElement.scrollWidth <= window.innerWidth + 2`));
  // 1 Marché
  check(name + " : 5 sections", await p.eval(`document.querySelectorAll("#marche-root .mk-nav .chip").length === 5`));
  check(name + " : couverture des sources et sources non couvertes", await p.eval(`(() => { const t = document.getElementById("marche-root").textContent; return t.includes("Sources collectées") && t.includes("Sources non couvertes") && t.includes("free-work-freelance"); })()`));
  check(name + " : trois séries de rémunération séparées", await p.eval(`(() => { const t = document.getElementById("marche-root").textContent; return t.includes("TJM annoncés") && t.includes("TJM négociés") && t.includes("Salaires annoncés"); })()`));
  check(name + " : tendances sans variation inventée", await p.eval(`document.getElementById("marche-root").textContent.includes("Tendance non calculée")`));
  check(name + " : classement non établi signalé", await p.eval(`document.getElementById("marche-root").textContent.includes("Classement non établi")`));
  await noOverflow("marché");
  await shot("1-marche", vp.mobile ? 4200 : 2600);
  // 2 Valeur du profil
  await sect("Valeur du profil");
  check(name + " : intitulés testés", await p.eval(`(() => { const t = document.getElementById("marche-root").textContent; return ["AI Solutions Architect", "AI Transformation Lead", "Consultant IA industrielle"].every(x => t.includes(x)); })()`));
  await p.eval(`[...document.querySelectorAll("#marche-root button")].find(x => x.textContent === "Détail").click()`);
  await sleep(300);
  check(name + " : calcul documenté (P25, effectifs)", await p.eval(`document.getElementById("marche-root").textContent.includes("P25=") || document.getElementById("marche-root").textContent.includes("non établie")`));
  await noOverflow("valeur");
  await shot("2-valeur", vp.mobile ? 4200 : 2600);
  // 3 Radar
  await sect("Radar");
  check(name + " : radar avec avertissement client final", await p.eval(`document.getElementById("marche-root").textContent.includes("Client final")`));
  check(name + " : liens annonces http(s) uniquement", await p.eval(`[...document.querySelectorAll("#marche-root a")].every(a => /^https?:/.test(a.href) && a.rel.includes("noopener"))`));
  await noOverflow("radar");
  await shot("3-radar", vp.mobile ? 4200 : 2200);
  // 4 Laboratoire
  await sect("Laboratoire");
  check(name + " : positionnements et règle de maturité", await p.eval(`(() => { const t = document.getElementById("marche-root").textContent; return t.includes("Aucune conclusion") && t.includes("Envois mûrs"); })()`));
  check(name + " : formulaires d'enregistrement présents", await p.eval(`document.querySelectorAll("#marche-root .mk-form").length === 3`));
  await noOverflow("labo");
  await shot("4-labo", vp.mobile ? 5200 : 2600);
  // 5 Recommandations
  await sect("Recommandations");
  check(name + " : recommandations + synthèse hebdomadaire + revue mensuelle + planifications", await p.eval(`(() => { const t = document.getElementById("marche-root").textContent; return t.includes("Recommandations GONA") && t.includes("Synthèse hebdomadaire — 2026-W") && t.includes("Revue mensuelle — 2026-") && t.includes("Planifications"); })()`));
  await noOverflow("reco");
  await shot("5-reco", vp.mobile ? 4200 : 2600);
  // Le banc n'a pas de backend Hermes : l'erreur de démarrage « Source indisponible » d'app.js n'est pas celle de l'onglet.
  const errs = p.consoleErrors().filter(e => !/Source indisponible|Failed to load resource/.test(e));
  check(name + " : aucune erreur console", errs.length === 0, errs.slice(0, 2).join(" | "));
} catch (e) { console.log("FAIL exception " + e.stack); fails++; }
b.close();
console.log(fails ? "ECHEC " + fails : "OK");
process.exit(fails ? 1 : 0);
