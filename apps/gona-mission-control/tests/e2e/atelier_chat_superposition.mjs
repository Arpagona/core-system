// Exclusivement sandbox.py, Kanban synthétique. Depuis apps/gona-mission-control :
// D=$(mktemp -d "$PWD/banc.XXXXXX")
// python3 -c 'from tests.test_atelier_projection import base; from pathlib import Path; import sys; base(Path(sys.argv[1]), [])' "$D"
// TMPDIR="$D" HOME="$D" HERMES_KANBAN_DB="$D/boards/gona/kanban.db" ATELIER_GONA_DB="$D/boards/gona/kanban.db" python3 tests/e2e/sandbox.py 8745
// BASE=http://127.0.0.1:<port libre> TOKEN=sandbox-token node tests/e2e/atelier_chat_superposition.mjs <captures> <préfixe>
import assert from "node:assert/strict";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { launch, newPage, sleep } from "./cdp.mjs";

const { BASE, TOKEN } = process.env;
assert.ok(/^http:\/\/127\.0\.0\.1:\d+$/.test(BASE || ""), "Utiliser le banc local dédié");
assert.ok(!["8710", "8790"].includes(String(BASE).split(":").pop()), "Jamais la production");
assert.ok(TOKEN === "sandbox-token", "Jeton du banc obligatoire");
const [dossier = ".", prefixe = "passe-b"] = process.argv.slice(2);
mkdirSync(dossier, { recursive: true });

async function parcours(p, mobile) {
  const format = mobile ? "mobile" : "bureau";
  const capture = nom => p.shot(join(dossier, prefixe + "-" + format + "-" + nom + ".png"));
  function controle(nom, ok) {
    assert.ok(ok, format + " — " + nom);
    console.log("✓", format, nom);
  }
  const verifier = async (nom, expr) => controle(nom, await p.eval(expr));
  const attendre = async (nom, expr) => controle(nom, await p.waitFor(expr, 15000));
  const onglet = vue => p.click('.tab[data-view="' + vue + '"]');
  const posts = chemin => p.events.filter(e => e.method === "Network.requestWillBeSent" &&
    e.params.request.method === "POST" && new URL(e.params.request.url).pathname === chemin);
  const saisir = texte => p.eval(`(() => {
    const t = $("text");
    t.focus({preventScroll:true}); t.value = ${JSON.stringify(texte)};
    t.dispatchEvent(new Event("input", {bubbles:true}));
  })()`);
  async function touche(key) {
    for (const type of ["keyDown", "keyUp"])
      await p.cmd("Input.dispatchKeyEvent", { type, key, code:key, windowsVirtualKeyCode:key === "Escape" ? 27 : 13 });
  }
  async function geste(id) {
    const {x,y} = await p.eval(`(() => {
      const r = $(${JSON.stringify(id || "atelier-frame")}).getBoundingClientRect();
      const pt = ${id ? "{x:r.width/2,y:r.height/2}" : 'banc.gona()'};
      return {x:r.left+pt.x, y:r.top+pt.y};
    })()`);
    if (mobile) {
      await p.cmd("Input.dispatchTouchEvent", {type:"touchStart", touchPoints:[{x,y}]});
      await p.cmd("Input.dispatchTouchEvent", {type:"touchEnd", touchPoints:[]});
    } else {
      for (const type of ["mousePressed","mouseReleased"])
        await p.cmd("Input.dispatchMouseEvent", {type,x,y,button:"left",clickCount:1});
    }
  }
  async function ouvrir() {
    // Sunset : le clic sur GONA ouvre sa fiche, d'où « Parler à GONA » demande le fil à Mission Control.
    await geste();
    await attendre("Fiche GONA de Sunset", `(() => { const a=banc.doc.querySelector("aside");
      if (!a || a.hidden) return false;
      const b=[...a.querySelectorAll("button")].find(x => x.textContent.trim() === "Parler à GONA");
      return !!(b && b.offsetWidth); })()`);
    await p.eval(`(() => { const b=[...banc.doc.querySelectorAll("aside button")]
      .find(x => x.textContent.trim() === "Parler à GONA"); b.click(); return true; })()`);
    await attendre("GONA ouvre le fil actif", 'AtelierChat.estOuvert() && $("atelier-chat-slot").contains(banc.log)');
    await sleep(250);
  }
  async function ferme() {
    await attendre("Retour à la scène", '!AtelierChat.estOuvert() && !$("atelier-chat").offsetWidth');
    await p.eval(`banc.fermerPanneau()`);
    await sleep(400);
    await verifier("Cadrage, fenêtre et source inchangés", `banc.intact() && banc.cadrage() === banc.cam0 &&
      document.activeElement === banc.cadre && document.elementFromPoint(...banc.centre(banc.cadre)) === banc.cadre`);
  }
  const fini = async texte => {
    await attendre("Réponse complète et unique à " + texte,
      `!busy && !stream?.active && banc.unique(${JSON.stringify(texte)})`);
    await sleep(500); // Laisser finir la réconciliation normale de l’historique.
  };
  if (mobile) await p.cmd("Emulation.setTouchEmulationEnabled", {enabled:true});
  await p.goto(BASE + "/?t=" + TOKEN);
  await attendre("Banc API avec Kanban de test", `!$("app-view").hidden && window.MC_BACKEND === "api" &&
    session && commands.length && !document.querySelector('.tab[data-view="atelier"]').hidden`);
  await onglet("chat");
  await verifier("Nouvelle session dédiée", '(async () => {const avant=session; await runCommand("/new"); return session && session!==avant})()');
  await p.eval(`window.banc = {
    log:$("log"), cadre:$("atelier-frame"), session,
    centre(el) { const r=el.getBoundingClientRect(); return [r.left+r.width/2,r.top+r.height/2]; },
    accessible(el) { return el.offsetWidth && el.contains(document.elementFromPoint(...this.centre(el))); },
    unique(texte) {
      const compte = (role, mot) => [...this.log.querySelectorAll(".msg."+role)]
        .filter(el => el.textContent.includes(mot)).length;
      return compte("user",texte)===1 && compte("assistant","Réponse à : "+texte)===1 &&
        this.log.textContent.split("Réponse à : "+texte).length===2;
    },
    gona() { const g=this.doc.querySelector("#gona"), r=g.getBoundingClientRect();
      return {x:r.left+r.width/2, y:r.top+r.height/2}; },
    cadrage() { const v=this.doc.querySelector("#villa");
      return JSON.stringify([v.style.transform, v.style.width, v.style.height]); },
    fermerPanneau() { const d=this.doc, f=d.querySelector("#fermer");
      if (!d.querySelector("aside").hidden && f) f.click();
      return d.querySelector("aside").hidden; },
    intact() { return this.cadre.src===this.src && this.cadre.contentWindow===this.scene &&
      this.scene.__banc===1 && this.scene.document===this.doc; }
  }; true`);
  const avant = "Bonjour " + format, direct = "Décris le trajet du dossier vers la production " + format;
  const lent = "lent retour dans le fil " + format, brouillon = "brouillon à garder";
  await saisir(avant);
  await geste("send");
  await fini(avant);
  await saisir(brouillon);
  await p.eval(`banc.log.dataset.banc="fil-1"; banc.n=banc.log.childNodes.length;
    banc.messages=banc.log.querySelectorAll(".msg").length; banc.texte=banc.log.textContent; true`);
  await capture("conversation-avant");
  await onglet("atelier");
  await attendre("Scène Sunset réelle prête", `(() => { const w=banc.cadre.contentWindow, d=w && w.document;
    if (!d || !d.querySelector("#decor")) return false;
    const i=d.querySelector("#decor"), c=d.querySelector("#compteurs");
    return !!(i.complete && i.naturalWidth>0 && c && !c.innerText.includes("–")); })()`);
  await sleep(1200);
  await p.eval(`banc.scene=banc.cadre.contentWindow; banc.scene.__banc=1; banc.doc=banc.scene.document;
    banc.src=banc.cadre.src; banc.cam0=banc.cadrage(); true`);
  await capture("atelier-avant");

  // Exécuter postMessage dans la fenêtre émettrice, même sous la CSP sans script inline.
  await p.eval(`new Promise(resolve => {
    const f=document.createElement("iframe"); f.hidden=true; f.srcdoc="<p>tiers</p>";
    f.onload=()=>resolve(true); document.body.append(f);
  })`);
  async function depuis(url, expression) {
    const {frameTree} = await p.cmd("Page.getFrameTree");
    const {frame} = frameTree.childFrames.find(c => c.frame.url.startsWith(url));
    const contexte = p.events.findLast(e => e.method==="Runtime.executionContextCreated" &&
      e.params.context.auxData?.frameId===frame.id && e.params.context.auxData.isDefault);
    const r = await p.cmd("Runtime.evaluate", {contextId:contexte.params.context.id, expression});
    assert.ok(!r.exceptionDetails, "Exécution dans " + url);
  }
  const demande = '{source:"gona-atelier",type:"conversation:ouvrir"}';
  const refus = await p.eval("AtelierChat.refuses");
  await depuis("about:srcdoc", `parent.postMessage(${demande},location.ancestorOrigins[0])`);
  await attendre("Iframe tierce refusée", `AtelierChat.refuses===${refus+1} && !AtelierChat.estOuvert()`);
  await p.eval(`window.postMessage(${demande},location.origin);
    window.dispatchEvent(new MessageEvent("message",{source:banc.scene,origin:"https://tiers.invalid",data:${demande}}))`);
  await depuis(BASE+"/atelier", `parent.postMessage({type:"conversation:ouvrir"},location.origin);
    parent.postMessage(null,location.origin);
    parent.postMessage({source:"gona-atelier",type:"autre"},location.origin)`);
  await attendre("Fenêtre parente, origine et type refusés", `AtelierChat.refuses===${refus+4} && !AtelierChat.estOuvert()`);
  await ouvrir();
  await verifier("Fil unique, historique, session, brouillon et scène", `
    $("log")===banc.log && banc.log.dataset.banc==="fil-1" && banc.log.childNodes.length===banc.n &&
    banc.log.querySelectorAll(".msg").length===banc.messages && banc.log.textContent===banc.texte &&
    session===banc.session && $("text").value==="${brouillon}" && document.activeElement===$("text") &&
    banc.intact() && AtelierChat.messages().at(-1).accepte`);
  await verifier("Calque, croix, en-tête, fil et composeur accessibles", `(() => {
    const c=$("atelier-chat"), r=c.getBoundingClientRect(), f=banc.cadre.getBoundingClientRect();
    const x=$("atelier-chat-x"), h=$("view-chat").querySelector(".section-head").getBoundingClientRect();
    const l=banc.log.getBoundingClientRect(), form=$("chat-form").getBoundingClientRect();
    return r.width*r.height>=.9*f.width*f.height && c.contains(document.elementFromPoint(...banc.centre(banc.cadre))) &&
      x.offsetWidth>=44 && x.offsetHeight>=44 && [x,$("send"),$("text")].every(el=>banc.accessible(el)) &&
      h.height>0 && h.bottom<=l.top+1 && l.height>0 && l.bottom<=form.top+1 && form.bottom<=innerHeight &&
      c.scrollWidth<=c.clientWidth && document.documentElement.scrollWidth<=innerWidth &&
      (!${mobile} || $("view-chat").offsetWidth>=f.width-1);
  })()`);
  await capture("superposition-ouverte");

  await saisir(direct);
  // Recliquer sur le même bouton pendant le submit, sans risquer de toucher Stop à sa place.
  await p.eval(`$("chat-form").addEventListener("submit", () => {
    banc.verrou = sending && $("send").disabled;
    $("send").click();
  }, {once:true})`);
  await geste("send");
  const partiel = `AtelierChat.estOuvert() && stream?.active && banc.log=== $("log") &&
    banc.log.querySelector(".assistant.streaming")?.textContent.includes("Réponse")`;
  await attendre("Réponse en direct", partiel);
  await capture("reponse-en-direct");
  await fini(direct);
  await verifier("Envoi verrouillé et fil conservé", "banc.verrou && AtelierChat.estOuvert() && banc.log===$('log')");
  controle("Un POST par envoi", posts("/api/chat").length===2);

  await saisir("");
  await p.cmd("Input.insertText", {text:"/"});
  await attendre("Menu des commandes dans le calque", `$("atelier-chat").contains($("command-menu")) && $("command-menu").offsetHeight>0`);
  await p.cmd("Input.insertText", {text:"status"});
  await touche("Enter");
  await attendre("Commande de lecture dans la session active", `AtelierChat.estOuvert() && session===banc.session &&
    [...banc.log.querySelectorAll(".cmd")].some(el=>el.textContent.includes("/status") && el.textContent.includes(session)) &&
    banc.unique("${avant}") && banc.unique("${direct}")`);

  await saisir(lent);
  await geste("send");
  await attendre("Début de la réponse lente", partiel);
  await p.eval(`banc.bulle=stream.bubble; banc.debut=banc.bulle.textContent; true`);
  await geste("atelier-chat-x");
  await ferme();
  await verifier("Tour actif derrière la scène", "stream?.active && stream.bubble===banc.bulle");
  await capture("reponse-en-cours-ferme");
  await ouvrir();
  await attendre("La même bulle continue de s’écrire", `stream?.active && stream.bubble===banc.bulle &&
    banc.log.contains(banc.bulle) && banc.bulle.textContent.length>banc.debut.length`);
  await fini(lent);

  await saisir("/");
  await attendre("Menu avant Échap", '!$("command-menu").hidden');
  await touche("Escape");
  await verifier("Premier Échap réservé au menu", '$("command-menu").hidden && AtelierChat.estOuvert() && $("text").value==="/"');
  await touche("Escape");
  await ferme();
  await ouvrir();
  await saisir(brouillon);
  await touche("Escape");
  await ferme();
  await capture("retour-scene");
  await ouvrir();
  await verifier("Retour Android consommé", "window.MCBack()===true");
  await ferme();

  for (const ouvert of [false,true]) {
    if (ouvert) {
      await onglet("atelier");
      await sleep(600);
      await ouvrir();
    }
    await onglet("chat");
    await sleep(550);
    await verifier("Retour Conversation depuis le calque " + (ouvert ? "ouvert" : "fermé"), `
      !AtelierChat.estOuvert() && !$("atelier-chat-slot").childElementCount &&
      $("view-chat").parentElement.matches(".workspace") && $("view-chat").nextElementSibling===$("view-atelier") &&
      !$("view-chat").classList.contains("superpose") && !("atelierChat" in $("app-view").dataset) &&
      $("log")===banc.log && banc.log.offsetHeight>0 && session===banc.session && $("text").value==="${brouillon}" &&
      ${JSON.stringify([avant,direct,lent])}.every(texte=>banc.unique(texte))`);
  }
  await capture("retour-conversation");
  await depuis(BASE+"/atelier", `parent.postMessage(${demande},location.origin)`);
  await attendre("Demande ignorée hors Atelier", `AtelierChat.refuses===${refus+5}`);
  await verifier("Aucune ouverture hors Atelier", '!AtelierChat.estOuvert() && $("view-chat").parentElement.matches(".workspace")');
  controle("Trois envois sans doublon et aucune commande de scène",
    posts("/api/chat").length===3 && !posts("/api/atelier/cmd").length);
  assert.deepEqual(p.consoleErrors(), [], format + " — console");
}

const navigateur = await launch(Number(process.env.CDP_PORT || 9483));
try {
  for (const mobile of [false,true]) {
    const p = await newPage(navigateur.port, mobile ? {width:390,height:844,mobile} : {width:1440,height:900});
    try { await parcours(p,mobile); }
    catch (e) { console.error(e, p.consoleErrors()); process.exitCode = 1; }
    finally { await p.cmd("Page.close"); p.close(); }
  }
} finally { navigateur.close(); }
