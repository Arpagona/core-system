// Entrée Sunset par défaut dans la navigation principale (01/01/2027, consigne Thibaud).
// Exclusivement sandbox.py, Kanban synthétique. Depuis apps/gona-mission-control :
// D=$(mktemp -d "$PWD/banc.XXXXXX")
// python3 -c 'from tests.test_atelier_projection import base; from pathlib import Path; import sys; base(Path(sys.argv[1]), [])' "$D"
// TMPDIR="$D" HOME="$D" HERMES_KANBAN_DB="$D/boards/gona/kanban.db" ATELIER_GONA_DB="$D/boards/gona/kanban.db" python3 tests/e2e/sandbox.py 8745
// BASE=http://127.0.0.1:<port libre> TOKEN=sandbox-token node tests/e2e/atelier_sunset_defaut.mjs <captures>
import assert from "node:assert/strict";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { launch, newPage, sleep } from "./cdp.mjs";

const { BASE, TOKEN } = process.env;
assert.ok(/^http:\/\/127\.0\.0\.1:\d+$/.test(BASE || ""), "Utiliser le banc local dédié");
assert.ok(!["8710", "8790"].includes(String(BASE).split(":").pop()), "Jamais la production");
assert.ok(TOKEN === "sandbox-token", "Jeton du banc obligatoire");
const [dossier = "."] = process.argv.slice(2);
mkdirSync(dossier, { recursive: true });

const ENTREE = '.tab[data-view="atelier"]';
const APP_PRET = `!$("app-view").hidden && window.MC_BACKEND === "api" &&
  !document.querySelector('.tab[data-view="atelier"]').hidden`;
const SUNSET_PRET = `(() => {
  const w=$("atelier-frame")?.contentWindow, e=w?.__sunset3d?.etat();
  return w?.document.body?.dataset.pret==="1" && e?.monde==="reel" && e.fictif===false &&
    e.indisponible===false && !w.document.querySelector("#compteurs").innerText.includes("–");
})()`;
const LEGERE_PRET = `(() => { const f=$("atelier-frame"), w=f&&f.contentWindow, d=w&&w.document;
  if(!d||!d.querySelector("#decor")) return false;
  const i=d.querySelector("#decor"), c=d.querySelector("#compteurs");
  return !!(i.complete && i.naturalWidth>0 && c && !c.innerText.includes("–")); })()`;
const CLASSIQUE_PRET = `(() => { const f=$("atelier-frame"), w=f&&f.contentWindow;
  return !!(w && w.document.title.includes("banc de test V2") && w.__atelier); })()`;
const ETAT = `(() => {
  const f=$("atelier-frame"), w=f.contentWindow, d=w.document;
  const b=document.querySelector(${JSON.stringify(ENTREE)}), r=b.getBoundingClientRect(), cs=getComputedStyle(b);
  const svg=b.querySelector("svg"), q=f.getBoundingClientRect();
  return { vue:$("app-view").dataset.view, param:new URLSearchParams(location.search).get("atelier"),
    src:f.getAttribute("src"), url:w.location.pathname+w.location.search, titre:d.title,
    sunset:!!w.__sunset3d, classique:!!w.__atelier,
    decor:d.querySelector("#decor")?d.querySelector("#decor").naturalWidth:0,
    compteurs:d.querySelector("#compteurs")?d.querySelector("#compteurs").innerText.replace(/\\s+/g," ").trim():"",
    mode:d.querySelector("#mode")?d.querySelector("#mode").textContent:"",
    flux:d.querySelector("#flux")?d.querySelector("#flux").textContent:"",
    texte:b.innerText.trim(), svg:svg?svg.querySelectorAll("path").length:0,
    fond:cs.backgroundImage, couleur:cs.color, poids:cs.fontWeight,
    actif:b.classList.contains("on"), aria:b.getAttribute("aria-label"),
    h:Math.round(r.height), l:Math.round(r.left), droite:Math.round(r.right),
    haut:Math.round(r.top), bas:Math.round(r.bottom),
    largeur:innerWidth, hauteur:innerHeight, debordement:document.documentElement.scrollWidth,
    selecteur:document.querySelectorAll(".atelier-vues, [data-atelier-vue]").length,
    ancienTitre:document.querySelector("#nav").innerText.includes("L'Atelier"),
    cadre:{ h:Math.round(q.height), bas:Math.round(q.bottom) } };
})()`;

function rgb(txt) { const m = txt.match(/rgba?\(([^)]+)\)/); return m ? m[1].split(",").slice(0, 3).map(Number) : null; }
function luminance([r, g, b]) {
  const f = c => { c /= 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
}
function contraste(a, b) { const la = luminance(a), lb = luminance(b); return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05); }

async function parcours(mobile) {
  const format = mobile ? "mobile" : "bureau";
  const navigateur = await launch(9831 + (mobile ? 1 : 0));
  const p = await newPage(navigateur.port, mobile ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 });
  let n = 0;
  const controle = (nom, ok) => { assert.ok(ok, format + " — " + nom); n++; console.log("✓", format, nom); };
  const capture = nom => p.shot(join(dossier, "sunset-" + format + "-" + nom + ".png"));
  const etat = () => p.eval(ETAT);
  async function clicReel(x, y) {
    if (mobile) {
      await p.cmd("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y }] });
      await p.cmd("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
    } else {
      for (const type of ["mousePressed", "mouseReleased"])
        await p.cmd("Input.dispatchMouseEvent", { type, x, y, button: "left", clickCount: 1 });
    }
  }
  const centre = sel => p.eval(`(() => { const el=document.querySelector(${JSON.stringify(sel)});
    if (!el) return null; const r=el.getBoundingClientRect();
    return { x:r.left+r.width/2, y:r.top+r.height/2, ok:r.width>0 && r.height>0 && el.contains(document.elementFromPoint(r.left+r.width/2, r.top+r.height/2)) }; })()`);
  async function ouvrirMenu() {
    if (!mobile) return;
    if (!(await p.eval(`document.body.classList.contains("nav-open")`))) {
      // Sur téléphone : ☰ Menu du bandeau dans l'Atelier, ☰ de l'en-tête Conversation dans le chat.
      const t = await p.eval(`(() => { for (const sel of ["#nav-toggle", "#chat-menu"]) {
        const e = document.querySelector(sel); const r = e.getBoundingClientRect();
        if (r.width > 0 && r.height > 0) return { sel, x:r.left+r.width/2, y:r.top+r.height/2,
          ok:e.contains(document.elementFromPoint(r.left+r.width/2, r.top+r.height/2)) };
      } return null; })()`);
      assert.ok(t && t.ok, format + " — bouton Menu cliquable");
      await clicReel(t.x, t.y); await p.waitFor(`document.body.classList.contains("nav-open")`, 4000); await sleep(350);
    }
  }
  async function entreeSunset() {
    await ouvrirMenu();
    const pt = await centre(ENTREE);
    assert.ok(pt && pt.ok, format + " — entrée Sunset visible et cliquable");
    await clicReel(pt.x, pt.y);
  }
  try {
    if (mobile) await p.cmd("Emulation.setTouchEmulationEnabled", { enabled: true });
    await p.goto(BASE + "/?t=" + TOKEN, 2200);
    controle("Application prête sur le banc", await p.waitFor(APP_PRET, 25000));

    // 1. Le bouton de navigation, avant tout clic : focus visible et style.
    let a = await etat();
    controle("Entrée « Sunset » dans la navigation (plus de « L'Atelier »)", a.texte === "Sunset" && !a.ancienTitre);
    controle("Icône SVG soleil couchant et palmier", a.svg >= 3);
    controle("Dégradé orange vers rose", /rgb\(255, 159, 67\)/.test(a.fond) && /rgb\(255, 122, 89\)/.test(a.fond) && /rgb\(255, 92, 138\)/.test(a.fond));
    const encre = rgb(a.couleur);
    const stops = [rgb("rgb(255, 159, 67)"), rgb("rgb(255, 122, 89)"), rgb("rgb(255, 92, 138)")];
    const ratios = stops.map(s => contraste(encre, s));
    controle("Texte sombre contrasté sur les trois arrêts (min " + Math.min(...ratios).toFixed(2) + " >= 4,5)",
      Math.min(...ratios) >= 4.5 && Number(a.poids) >= 600);
    controle("Aucun sélecteur intermédiaire", a.selecteur === 0);
    await ouvrirMenu();
    a = await etat();
    controle("Entrée entière dans l'écran", a.l >= 0 && a.droite <= a.largeur && a.haut >= 0 && a.bas <= a.hauteur);
    await capture(mobile ? "0-menu-sunset" : "0-navigation-sunset");

    // Focus clavier : la tabulation depuis Conversation atteint Sunset avec le contour cyan.
    await p.eval(`document.querySelector('.tab[data-view="chat"]').focus(), true`);
    let focus = null;
    for (let i = 0; i < 8 && !(focus && focus.sunset); i++) {
      for (const type of ["keyDown", "keyUp"])
        await p.cmd("Input.dispatchKeyEvent", { type, key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
      focus = await p.eval(`(() => { const e=document.activeElement; if (!e) return null; const cs=getComputedStyle(e);
        return { sunset:e.classList.contains("tab-sunset"), fv:e.matches(":focus-visible"), style:cs.outlineStyle,
          w:parseFloat(cs.outlineWidth), c:cs.outlineColor }; })()`);
    }
    controle("Tabulation : focus clavier visible sur Sunset (contour 3 px cyan)",
      focus && focus.sunset && focus.fv && focus.style === "solid" && focus.w >= 3 && focus.c === "rgb(76, 215, 246)");

    // 2. Clic sur Sunset : Sunset réel direct, sans paramètre d'URL.
    await entreeSunset();
    controle("Sunset réel chargé directement", await p.waitFor(SUNSET_PRET, 45000));
    await sleep(1800);
    a = await etat();
    controle("Vue Atelier ouverte", a.vue === "atelier" && a.actif);
    controle("Iframe en Sunset 3D réel", a.src === "/atelier?monde=reel&vue=sunset3d" && a.url === a.src);
    controle("Scène et décompte réels", a.sunset && !a.classique && /\d/.test(a.compteurs));
    controle("Aucun paramètre ?atelier dans l'adresse", a.param === null);
    // Sur téléphone le tiroir se referme à l'ouverture : le bouton a déjà été mesuré tiroir ouvert.
    controle("Bouton actif, scène dans l'écran, sans débordement", a.actif && a.debordement <= a.largeur &&
      a.cadre.h > (mobile ? 300 : 500) && a.cadre.bas <= a.hauteur + 0.5 &&
      (mobile || (a.h >= 44 && a.l >= 0 && a.droite <= a.largeur && a.haut >= 0)));
    await capture("1-sunset-direct");

    // 3. Rechargement : Sunset reste la vue par défaut.
    await p.cmd("Page.reload", { ignoreCache: true });
    await sleep(2200);
    controle("Application prête après rechargement", await p.waitFor(APP_PRET, 25000));
    if ((await p.eval(`$("app-view").dataset.view`)) !== "atelier") await entreeSunset();
    controle("Sunset après rechargement", await p.waitFor(SUNSET_PRET, 45000));
    await sleep(1200);
    a = await etat();
    controle("Rechargement sans paramètre garde Sunset", a.sunset && !a.classique && a.param === null && a.url === "/atelier?monde=reel&vue=sunset3d");
    await capture("2-apres-rechargement");

    // 4. Ancienne vue : accès secondaire discret dans Sunset.
    // Bureau : lien du bandeau Sunset. Téléphone : lien rangé dans le menu ☰ de Sunset (bandeau trop étroit).
    const dansIframe = expr => p.eval(`(() => { const f=$("atelier-frame"), q=f.getBoundingClientRect(), d=f.contentDocument;
      const el=${expr}; if (!el) return null; const r=el.getBoundingClientRect();
      return { x:q.left+r.left+r.width/2, y:q.top+r.top+r.height/2, ok:r.width>0 && r.height>0, texte:(el.textContent||"").trim() }; })()`);
    const legere = await dansIframe('d.querySelector("#legere")');
    controle("Lien Vue légère", legere?.ok && legere.texte === "Vue légère");
    await clicReel(legere.x, legere.y);
    controle("Vue légère prête", await p.waitFor(LEGERE_PRET, 30000));
    a = await etat();
    controle("Vue légère réelle", a.decor > 0 && a.mode.startsWith("Réel") && a.url.includes("vue=sunset&monde=reel"));
    await entreeSunset();
    await sleep(600);
    controle("Vue légère conservée", (await etat()).url === a.url);
    let lien = await dansIframe('d.querySelector("#ancien")');
    if (mobile) {
      controle("Bandeau téléphone : ancienne vue rangée dans le menu ☰", !lien || !lien.ok);
      const menu = await dansIframe('d.querySelector("#menu")');
      assert.ok(menu && menu.ok, format + " — menu ☰ de Sunset cliquable");
      await clicReel(menu.x, menu.y);
      await p.waitFor(`!$("atelier-frame").contentDocument.querySelector("aside").hidden`, 6000);
      await sleep(400);
      await capture("3-menu-sunset");
      lien = await dansIframe('[...d.querySelectorAll("aside a, aside button")].find(e => e.textContent.trim() === "Ancienne vue")');
    }
    controle("Accès secondaire « Ancienne vue » présent et visible", lien && lien.ok && lien.texte === "Ancienne vue");
    await clicReel(lien.x, lien.y);
    controle("Ancienne vue chargée dans l'iframe", await p.waitFor(CLASSIQUE_PRET, 30000));
    await sleep(900);
    a = await etat();
    controle("Ancienne vue sans paramètre vue=sunset", a.classique && !a.sunset && a.url.startsWith("/atelier") && !/vue=sunset/.test(a.url));
    controle("Aucun sélecteur, bouton Sunset toujours là", a.selecteur === 0 && a.texte === "Sunset" && (mobile || a.h >= 44));
    await capture("3-ancienne-vue");

    // 5. L'entrée Sunset ramène Sunset depuis l'ancienne vue.
    await entreeSunset();
    controle("Sunset ramené par l'entrée Sunset", await p.waitFor(SUNSET_PRET, 45000));
    await sleep(1500);
    a = await etat();
    controle("Retour Sunset confirmé", a.sunset && !a.classique && a.param === null && a.url === "/atelier?monde=reel&vue=sunset3d");
    await capture("4-retour-sunset");

    // 6. Liens directs conservés : ?atelier=classique ouvre l'ancienne vue, ?atelier=sunset Sunset.
    // (La session est déjà ouverte : le jeton de connexion redirige vers / et ne porte pas de paramètre.)
    await p.goto(BASE + "/?atelier=classique", 2200);
    controle("Lien direct ?atelier=classique : application prête", await p.waitFor(APP_PRET, 25000));
    if ((await p.eval(`$("app-view").dataset.view`)) !== "atelier") await entreeSunset();
    controle("Lien direct ?atelier=classique : ancienne vue", await p.waitFor(CLASSIQUE_PRET, 30000));
    await p.goto(BASE + "/?atelier=legere", 2200);
    controle("Lien direct ?atelier=legere : application prête", await p.waitFor(APP_PRET, 25000));
    if ((await p.eval(`$("app-view").dataset.view`)) !== "atelier") await entreeSunset();
    controle("Lien direct ?atelier=legere : vue légère", await p.waitFor(LEGERE_PRET, 30000));
    controle("Mode réel demandé", (await etat()).url === "/atelier?monde=reel&vue=sunset");
    await p.goto(BASE + "/?atelier=sunset", 2200);
    controle("Lien direct ?atelier=sunset : application prête", await p.waitFor(APP_PRET, 25000));
    if ((await p.eval(`$("app-view").dataset.view`)) !== "atelier") await entreeSunset();
    controle("Lien direct ?atelier=sunset : Sunset", await p.waitFor(SUNSET_PRET, 45000));

    const erreurs = p.consoleErrors();
    controle("Aucune erreur console", erreurs.length === 0);
    controle(format + " : " + n + " contrôles", true);
  } finally {
    p.close();
    navigateur.close();
  }
}

for (const mobile of [false, true]) await parcours(mobile);
