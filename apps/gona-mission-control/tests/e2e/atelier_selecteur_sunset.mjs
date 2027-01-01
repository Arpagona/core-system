// Sélecteur de vue de L'Atelier (carte t_6bf509bf) : Sunset Headquarters visible et cliquable depuis
// l'application, sans paramètre d'URL spécial ; la vue classique reste le défaut ; liens directs préservés.
// Exclusivement sandbox.py, Kanban synthétique. Depuis apps/gona-mission-control :
// D=$(mktemp -d "$PWD/banc.XXXXXX")
// python3 -c 'from tests.test_atelier_projection import base; from pathlib import Path; import sys,os,time; n=int(time.time()); base(Path(sys.argv[1]), [dict(id="t_sunset", title="Mission de recette", status="running", assignee="gpt5", tenant="arpagona", created_at=n-600, current_run_id=7, result=None)], runs=[(7,"t_sunset","gpt5","running",os.getpid(),n-300,n-3,None)], events=[("t_sunset",7,"commented",None,n-5)])' "$D"
// TMPDIR="$D" HOME="$D" HERMES_KANBAN_DB="$D/boards/gona/kanban.db" ATELIER_GONA_DB="$D/boards/gona/kanban.db" python3 tests/e2e/sandbox.py 8745
// BASE=http://127.0.0.1:<port libre> TOKEN=sandbox-token node tests/e2e/atelier_selecteur_sunset.mjs <captures> <préfixe>
import assert from "node:assert/strict";
import { existsSync, mkdirSync } from "node:fs";
import { join } from "node:path";
import { launch, newPage, sleep } from "./cdp.mjs";

const { BASE, TOKEN } = process.env;
assert.ok(/^http:\/\/127\.0\.0\.1:\d+$/.test(BASE || ""), "Utiliser le banc local dédié");
assert.ok(!["8710", "8790"].includes(String(BASE).split(":").pop()), "Jamais la production");
assert.ok(TOKEN === "sandbox-token", "Jeton du banc obligatoire");
const [dossier = ".", prefixe = "selecteur"] = process.argv.slice(2);
mkdirSync(dossier, { recursive: true });

async function parcours(browser, mobile) {
  const format = mobile ? "mobile" : "bureau";
  const p = await newPage(browser.port, mobile ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 });
  let controles = 0;
  const capture = nom => p.shot(join(dossier, prefixe + "-" + format + "-" + nom + ".png"));
  const controle = (nom, ok) => { assert.ok(ok, format + " — " + nom); controles++; console.log("✓", format, nom); };
  const verifier = async (nom, expr) => controle(nom, await p.eval(expr));
  const attendre = async (nom, expr) => controle(nom, await p.waitFor(expr, 30000));
  const appPrete = `!$("app-view").hidden && window.MC_BACKEND === "api" &&
    !document.querySelector('.tab[data-view="atelier"]').hidden`;
  const atelier = () => p.eval(`(() => {
    const f = $("atelier-frame"), v = $("view-atelier");
    const boutons = [...v.querySelectorAll("[data-atelier-vue]")];
    const w = f.contentWindow, d = w.document;
    return {
      src: f.getAttribute("src"), url: w.location.pathname + w.location.search,
      titre: d.title, classique: w.__atelier ? true : false, sunset: !!d.querySelector("#villa"),
      decor: d.querySelector("#decor") ? d.querySelector("#decor").naturalWidth : 0,
      compteurs: d.querySelector("#compteurs") ? d.querySelector("#compteurs").innerText.replace(/\\s+/g, " ").trim() : "",
      etat: boutons.map(b => [b.textContent.trim(), b.getAttribute("aria-pressed")]),
      cadre: (() => { const r = f.getBoundingClientRect(); return { l: r.left, t: r.top, w: r.width, h: r.height, b: r.bottom, r: r.right }; })(),
      vue: $("app-view").dataset.view, param: new URLSearchParams(location.search).get("atelier"),
      largeur: innerWidth, hauteur: innerHeight, debordement: document.documentElement.scrollWidth,
      mode: d.querySelector("#mode") ? d.querySelector("#mode").value : null,
      flux: d.querySelector("#flux") ? d.querySelector("#flux").textContent : null
    };
  })()`);
  const classicPrete = `(() => { const f = $("atelier-frame"); const d = f.contentWindow && f.contentWindow.document;
    return !!(d && d.title.includes("banc de test V2") && f.contentWindow.__atelier); })()`;
  const sunsetPrete = `(() => { const f = $("atelier-frame"); const d = f.contentWindow && f.contentWindow.document;
    if (!d || !d.querySelector("#decor")) return false;
    const img = d.querySelector("#decor"), cpt = d.querySelector("#compteurs");
    return !!(img.complete && img.naturalWidth > 0 && cpt && !cpt.innerText.includes("–")); })()`;
  // Activation réelle au point d'impact : souris sur bureau, toucher sur téléphone.
  async function clicReel(sel) {
    const pt = await p.eval(`(() => { const el = document.querySelector(${JSON.stringify(sel)});
      const r = el.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2,
        centre: !!el.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)),
        h: r.height, w: r.width, l: r.left, r: r.right, t: r.top, b: r.bottom }; })()`);
    controle("Cible " + sel + " atteignable et visible", pt.centre && pt.h >= (mobile ? 44 : 40) - 0.01 &&
      pt.w > 40 && pt.l >= -0.1 && pt.r <= (mobile ? 390 : 1440) + 0.1 && pt.t >= -0.1 &&
      pt.b <= (mobile ? 844 : 900) + 0.1);
    if (mobile) {
      await p.cmd("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: pt.x, y: pt.y }] });
      await p.cmd("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
    } else {
      for (const type of ["mousePressed", "mouseReleased"])
        await p.cmd("Input.dispatchMouseEvent", { type, x: pt.x, y: pt.y, button: "left", clickCount: 1 });
    }
  }
  async function ouvrirAtelier() {
    await p.eval(`(() => { const t = document.querySelector('.tab[data-view="atelier"]');
      if (${mobile} && !document.body.classList.contains("nav-open")) document.querySelector("#nav-toggle").click();
      t.click(); return true; })()`);
    await attendre("Onglet L'Atelier ouvert", `$("app-view").dataset.view === "atelier" && !$("view-atelier").hidden`);
  }
  try {
    if (mobile) await p.cmd("Emulation.setTouchEmulationEnabled", { enabled: true });
    await p.goto(BASE + "/?t=" + TOKEN, 1500);
    await attendre("Application connectée, onglet Atelier proposé", appPrete);

    // 1. Navigation normale : Atelier s'ouvre sur la vue classique et le sélecteur est visible tout de suite.
    await ouvrirAtelier();
    await attendre("Défaut : vue classique chargée", classicPrete);
    await sleep(700);
    let a = await atelier();
    controle("Défaut classique sans paramètre d'URL", a.vue === "atelier" && a.src === "/atelier?monde=reel" &&
      a.param === null && a.classique && !a.sunset);
    controle("Sélecteur explicite : Vue classique et Sunset Headquarters", JSON.stringify(a.etat) ===
      JSON.stringify([["Vue classique", "true"], ["Sunset Headquarters", "false"]]));
    controle("Sélecteur dans l'écran et sans débordement", a.debordement <= a.largeur &&
      a.cadre.h > (mobile ? 300 : 500) && a.cadre.b <= a.hauteur + 0.5 && a.cadre.w > 300);
    controles += 2;
    await capture("01-defaut-classique");

    // 2. Clic sur Sunset Headquarters : la villa remplace la scène, avec les données réelles.
    await clicReel('[data-atelier-vue="sunset"]');
    await attendre("Sunset prêt depuis le sélecteur", sunsetPrete);
    await sleep(1200);
    a = await atelier();
    controle("Sunset : iframe villa, même session, réel", a.url === "/atelier?monde=reel&vue=sunset" &&
      a.titre.includes("Villa") && a.sunset && !a.classique && a.mode === "reel" && a.decor > 0 &&
      a.etat[1][1] === "true" && a.etat[0][1] === "false");
    controle("Sunset : compteurs réels et connexion établie", /\d/.test(a.compteurs) && !a.compteurs.includes("–") &&
      a.flux === "Connecté");
    controle("Sunset : adresse de l'onglet cohérente", a.param === "sunset");
    await capture("02-sunset");

    // 3. Les autres onglets ne rechargent pas la scène choisie.
    await p.eval(`document.querySelector('.tab[data-view="chat"]').click()`);
    await sleep(500);
    await ouvrirAtelier();
    await sleep(600);
    a = await atelier();
    controle("Aller-retour d'onglet : Sunset conservé", a.url === "/atelier?monde=reel&vue=sunset" && a.sunset &&
      a.etat[1][1] === "true");

    // 4. Retour à la vue classique par le sélecteur.
    await clicReel('[data-atelier-vue="classique"]');
    await attendre("Retour vue classique depuis le sélecteur", classicPrete);
    await sleep(700);
    a = await atelier();
    controle("Retour classique : iframe et sélecteur", a.src === "/atelier?monde=reel" && a.classique && !a.sunset &&
      a.param === null && a.etat[0][1] === "true" && a.etat[1][1] === "false");
    await capture("03-retour-classique");

    // 5. Lien direct conservé : /?atelier=sunset ouvre Sunset à l'ouverture de l'onglet.
    await p.goto(BASE + "/?atelier=sunset", 1200);
    await attendre("Lien direct : application prête", appPrete);
    await ouvrirAtelier();
    await attendre("Lien direct : Sunset prêt", sunsetPrete);
    await sleep(900);
    a = await atelier();
    controle("Lien direct /?atelier=sunset préservé", a.url === "/atelier?monde=reel&vue=sunset" && a.sunset &&
      a.etat[1][1] === "true");
    await capture("04-lien-direct");

    // 6. Le lien interne « Ancienne vue » dans Sunset ramène la vue classique et le sélecteur suit.
    await p.eval(`(() => { const d = $("atelier-frame").contentWindow.document;
      const l = d.querySelector("#ancien"); l.click(); return l.getAttribute("href"); })()`);
    await attendre("Ancienne vue : retour classique dans l'iframe", classicPrete);
    await sleep(600);
    a = await atelier();
    controle("Ancienne vue : sélecteur synchronisé", a.url.startsWith("/atelier?monde=reel") && !a.sunset && a.classique &&
      a.etat[0][1] === "true" && a.etat[1][1] === "false" && a.param === null);
    await capture("05-ancienne-vue");

    // 7. Le choix explicite vaut pour les ouvertures suivantes sans paramètre ; le défaut reste classique sans choix.
    await clicReel('[data-atelier-vue="sunset"]');
    await attendre("Sunset choisi une seconde fois", sunsetPrete);
    await p.goto(BASE + "/", 1200);
    await attendre("Retour à l'application sans paramètre", appPrete);
    await ouvrirAtelier();
    await attendre("Choix mémorisé : Sunset rouvert sans paramètre", sunsetPrete);
    a = await atelier();
    controle("Choix explicite conservé hors paramètre d'URL", a.url === "/atelier?monde=reel&vue=sunset" &&
      a.etat[1][1] === "true");
    await p.eval(`localStorage.removeItem("mc.atelier.vue"); true`);
    await p.goto(BASE + "/", 1200);
    await attendre("Application prête après oubli du choix", appPrete);
    await ouvrirAtelier();
    await attendre("Sans choix : défaut classique", classicPrete);
    a = await atelier();
    controle("Défaut classique inchangé sans choix", a.src === "/atelier?monde=reel" && a.classique &&
      a.etat[0][1] === "true" && a.param === null);
    await capture("06-defaut-retrouve");
    assert.deepEqual(p.consoleErrors(), [], format + " — console sans erreur");
    console.log(format, controles, "contrôles");
  } finally { p.close(); }
}

for (const [i, mobile] of [[0, false], [1, true]]) {
  const navigateur = await launch(Number(process.env.CDP_PORT || 9487) + i);
  try { await parcours(navigateur, mobile); }
  finally { navigateur.close(); }
}
