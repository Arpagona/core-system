// Banc e2e du terminal « Codex CLI — Direct » dans L'Atelier (sandbox.py, Kanban synthétique).
// Aucun vrai Codex : un faux processus `codex exec` (binaire C « sleep ») + faux /proc + faux run.jsonl.
// Depuis apps/gona-mission-control :
//   D=$(mktemp -d "$PWD/banc.XXXXXX")
//   python3 -c 'from tests.test_atelier_projection import base; from pathlib import Path; import sys
//     base(Path(sys.argv[1]), [dict(id="t_termtest", title="Test terminal Codex", status="running",
//           assignee="gpt5", tenant="arpagona", created_at=1, current_run_id=3)])' "$D"
//   mkdir -p "$D/term/proc" "$D/term/racines"
//   TMPDIR="$D" HOME="$D" HERMES_KANBAN_DB="$D/boards/gona/kanban.db" ATELIER_GONA_DB="$D/boards/gona/kanban.db" \
//     GONA_MC_TERMINAL_PROC="$D/term/proc" GONA_MC_TERMINAL_RACINES="$D/term/racines" \
//     python3 tests/e2e/sandbox.py 8745
//   BASE=http://127.0.0.1:8745 TOKEN=sandbox-token TERM_DIR="$D/term" \
//     node tests/e2e/atelier_terminal.mjs <captures> <préfixe>
import assert from "node:assert/strict";
import { appendFileSync, chmodSync, copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync,
  readlinkSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { execFileSync, spawn } from "node:child_process";
import { join } from "node:path";
import { launch, newPage, sleep } from "./cdp.mjs";

const { BASE, TOKEN, TERM_DIR } = process.env;
assert.ok(/^http:\/\/127\.0\.0\.1:\d+$/.test(BASE || ""), "Utiliser le banc local dédié");
assert.ok(!["8710", "8790"].includes(String(BASE).split(":").pop()), "Jamais la production");
assert.ok(TOKEN === "sandbox-token", "Jeton du banc obligatoire");
assert.ok(TERM_DIR && existsSync(TERM_DIR), "TERM_DIR du banc obligatoire");
const [dossier = ".", prefixe = "terminal"] = process.argv.slice(2);
mkdirSync(dossier, { recursive: true });

const PROC = join(TERM_DIR, "proc");
const RACINES = join(TERM_DIR, "racines");
const BAC = join(RACINES, "boards", "gona", "workspaces", "t_termtest", "test1");
const RACINE = join(BAC, "racine");
const FICHIER = join(RACINE, "run.jsonl");
const BIN = join(TERM_DIR, "bin");
for (const d of [PROC, RACINE, BIN]) mkdirSync(d, { recursive: true });
// Repart propre : un run de banc abandonné (timeout) ne doit jamais fausser l'état de repos.
for (const e of readdirSync(PROC)) rmSync(join(PROC, e), { recursive: true, force: true });
rmSync(join(TERM_DIR, "codex.pid"), { force: true });

// ---- faux binaire codex (dort 60 s : processus réel, aucun quota, aucun réseau) -------------------
const codex = join(BIN, "codex");
const src = join(TERM_DIR, "codex.c");
if (!existsSync(codex)) {   // binaire « codex » de banc : dort, ne lit rien, ne parle à personne
  writeFileSync(src, `#include <unistd.h>\n#include <stdlib.h>\nint main(int argc, char **argv){\n  unsigned s = argc > 4 ? (unsigned)atoi(argv[4]) : 60u;\n  sleep(s); return 0;\n}\n`);
  execFileSync("gcc", ["-O0", "-o", codex, src]);
}
const launcher = join(BIN, "lancer_codex.sh");
writeFileSync(launcher, `#!/bin/bash\nset -u\nexport HERMES_KANBAN_TASK=t_termtest\ncd ${JSON.stringify(BAC)}\n${JSON.stringify(codex)} exec -m gpt-6.3-astra 240 &\necho $! > ${JSON.stringify(join(TERM_DIR, "codex.pid"))}\nwait\n`);
chmodSync(launcher, 0o755);

// ---- outils --------------------------------------------------------------------------------------
const ev = o => JSON.stringify(o) + "\n";
const ecrireRun = (lignes, encore = false) => {
  if (!encore) writeFileSync(FICHIER, "");
  for (const l of lignes) appendFileSync(FICHIER, ev(l));
};
function copierProc(pid) {
  const d = join(PROC, String(pid));
  mkdirSync(d, { recursive: true });
  // readFileSync/writeFileSync : copyFileSync rend 0 octet sur les fichiers /proc (st_size nul).
  for (const f of ["cmdline", "stat", "environ"]) writeFileSync(join(d, f), readFileSync(`/proc/${pid}/${f}`));
  const cwd = join(d, "cwd");
  if (existsSync(cwd)) rmSync(cwd, { force: true });
  symlinkSync(readlinkSync(`/proc/${pid}/cwd`), cwd);
}
const quitterProc = pid => rmSync(join(PROC, String(pid)), { recursive: true, force: true });

let serveurProc = null;
function demarrerFauxRun() {
  for (const d of [PROC]) for (const e of readdirSync(d)) rmSync(join(d, e), { recursive: true, force: true });
  rmSync(join(TERM_DIR, "codex.pid"), { force: true });
  ecrireRun([
    { type: "thread.started", thread_id: "x" },
    { type: "turn.started" },
    { type: "item.started", item: { id: "i1", type: "reasoning" } },
    { type: "item.completed", item: { id: "i1", type: "reasoning", text: "RAISONNEMENT-PRIVE-A-NE-PAS-MONTRER" } },
    { type: "item.completed", item: { id: "i2", type: "agent_message", text: "Je prépare la scène et le rendu. token=secret123" } },
    { type: "item.started", item: { id: "i3", type: "command_execution", command: "cat secret; token=secret123" } },
  ]);
  serveurProc = spawn("bash", [launcher, "racine", "inputs/brief.md", "sortie/recu.json"], { stdio: "ignore", detach: true });
  let pid = 0;
  const t0 = Date.now();
  while (Date.now() - t0 < 8000) {
    try {
      const v = Number(readFileSync(join(TERM_DIR, "codex.pid"), "utf8").trim());
      if (v > 1 && existsSync(`/proc/${v}/stat`) && Number(readFileSync(`/proc/${v}/stat`, "utf8").split(" ")[3]) === serveurProc.pid) { pid = v; break; }
    } catch {}
    execFileSync("sleep", ["0.1"]);
  }
  assert.ok(pid > 1, "faux codex réellement lancé (pid " + pid + ")");
  copierProc(serveurProc.pid);   // le lanceur (cmdline lancer_codex.sh + cwd du bac)
  copierProc(pid);               // le faux codex
  return pid;
}
function arreterFauxRun(pid) {
  try { process.kill(pid, "SIGTERM"); } catch {}
  try { process.kill(serveurProc.pid, "SIGTERM"); } catch {}
  quitterProc(pid);
  if (serveurProc) quitterProc(serveurProc.pid);
  serveurProc = null;
}

async function parcours(p, mobile) {
  const format = mobile ? "mobile" : "bureau";
  const capture = nom => p.shot(join(dossier, prefixe + "-" + format + "-" + nom + ".png"));
  const controle = (nom, ok) => { assert.ok(ok, format + " — " + nom); console.log("✓", format, nom); };
  const attendre = async (nom, expr, ms = 15000) => controle(nom, await p.waitFor(expr, ms));
  const cadre = "document.querySelector('#atelier-frame').contentDocument";
  const evalCadre = expr => p.eval(`(() => { const d = ${cadre}; const w = d.defaultView; return w.eval(${JSON.stringify(expr)}); })()`);
  const rect = sel => p.eval(`(() => { const d = ${cadre}; const e = d.querySelector(${JSON.stringify(sel)});
      if (!e) return null; const r = e.getBoundingClientRect();
      return {x:r.left, y:r.top, w:r.width, h:r.height, bas:r.bottom, droite:r.right}; })()`);

  if (mobile) await p.cmd("Emulation.setTouchEmulationEnabled", { enabled: true });
  await p.goto(BASE + "/?t=" + TOKEN);
  await attendre("Banc API avec Kanban de test", `!$("app-view").hidden && window.MC_BACKEND === "api" &&
    session && commands.length && !document.querySelector('.tab[data-view="atelier"]').hidden`);
  await p.click('.tab[data-view="atelier"]');
  await attendre("Scène réelle prête", `(() => { const f = $("atelier-frame"); const w = f.contentWindow;
    return !!(w && w.__atelier && w.__atelier.etat && w.__atelier.etat.snap && w.__atelier.etat.fluxOk); })()`);
  await sleep(900);

  // 1. Repos : terminal replié, discret, en coin, sans données inventées
  await attendre("Terminal présent et replié", `(() => { const d = ${cadre};
    const t = d.querySelector('#codex-terminal'); return !!t && t.dataset.ouvert === '0' &&
      d.querySelector('.ct-tete').getAttribute('aria-expanded') === 'false' && d.querySelector('.ct-corps').hidden; })()`);
  const r0 = await rect("#codex-terminal");
  const scene = await rect("#scene");
  controle("Replié : bandeau compact, bas de scène" + (mobile ? " sur toute la largeur" : " dans le coin bas-droit"),
    r0 && r0.h < 48 && r0.droite <= scene.droite + 1 && r0.bas <= scene.bas - 1 &&
    (mobile ? (r0.w >= scene.w - 20 && r0.x <= scene.x + 10)
            : (r0.w <= 350 && r0.bas <= scene.bas - 4 && r0.x > scene.x + scene.w * 0.45)));
  const etatApi = async () => (await (await fetch(BASE + "/api/atelier/terminal", {
    headers: { Cookie: await cookieSession() } })).json());
  let cookie = null;
  async function cookieSession() {
    if (cookie) return cookie;
    const r = await fetch(BASE + "/?t=" + TOKEN, { redirect: "manual" });
    cookie = (r.headers.get("set-cookie") || "").split(";")[0];
    return cookie;
  }
  const vide = await etatApi();
  controle("Serveur en attente ou dernier run, jamais de données fictives", ["attente", "fin"].includes(vide.etat));
  const libelleAttendu = { actif: "EN DIRECT", fin: "TERMINÉ", attente: "EN ATTENTE" }[vide.etat];
  await attendre("État affiché = état serveur (" + vide.etat + ")", `(() => { const d = ${cadre};
    return d.querySelector('#codex-terminal').dataset.etat === ${JSON.stringify(vide.etat)}; })()`);
  controle("Libellé d’état lisible", (await evalCadre("document.querySelector('.ct-etat').textContent"))
    .toUpperCase().includes(libelleAttendu));
  await capture("repos-replie");

  // 2. Clic : agrandi, lisible, sans recouvrir la barre de scène ni le panneau
  await p.eval(`(() => { const d = ${cadre}; d.querySelector('.ct-tete').click(); return true; })()`);
  await attendre("Agrandi au clic", `(() => { const d = ${cadre}; const t = d.querySelector('#codex-terminal');
    return t.dataset.ouvert === '1' && !d.querySelector('.ct-corps').hidden &&
      d.querySelector('.ct-tete').getAttribute('aria-expanded') === 'true'; })()`);
  await sleep(300);
  const r1 = await rect("#codex-terminal");
  const barre = await rect("#barre-scene");
  controle("Ouvert : dans la scène, sous la barre, sans couvrir le panneau", r1 && r1.h <= 240 &&
    r1.y >= barre.bas && r1.droite <= scene.droite && r1.bas <= scene.bas + 1);
  controle("Ouvert : mention lecture seule et aucun champ de saisie", await evalCadre(
    `(() => { const t = document.querySelector('#codex-terminal');
      return /lecture seule/i.test(t.querySelector('.ct-pied').textContent) &&
        t.querySelectorAll('input,textarea,select,form').length === 0; })()`));
  controle("Un seul terminal : pas de doublon", await evalCadre(`document.querySelectorAll('#codex-terminal').length === 1`));
  // Ligne d'attente lisible et stable (ne disparaît pas au sondage suivant)
  const ligneVide = `(() => { const t = document.querySelector('#codex-terminal');
    const li = document.querySelector('.ct-lignes .ct-vide');
    const ok = t.dataset.etat === 'attente' || t.dataset.etat === 'fin';
    return !!li && (!ok || /en attente d’un run|aucun run actif|lecture des événements/.test(li.textContent)); })()`;
  controle("Ligne d’attente lisible dans le corps", await evalCadre(ligneVide));
  await sleep(6500);
  controle("Ligne d’attente stable après un sondage", await evalCadre(ligneVide));
  await capture("repos-ouvert");

  // 3. Activité réelle : run vivant, événements horodatés, secrets et raisonnement exclus
  const pid = demarrerFauxRun();
  try {
    await attendre("Run actif détecté", `(() => { const d = ${cadre};
      return d.querySelector('#codex-terminal').dataset.etat === 'actif'; })()`, 40000);
    await attendre("Mission vérifiée affichée", `(() => { const d = ${cadre};
      return /Test terminal Codex/.test(d.querySelector('.ct-mission').textContent); })()`);
    await attendre("Message public affiché", `(() => { const d = ${cadre};
      return /Je prépare la scène/.test(d.querySelector('.ct-lignes').textContent); })()`);
    ecrireRun([{ type: "item.completed", item: { id: "i3", type: "command_execution", exit_code: 0 } },
               { type: "item.completed", item: { id: "i4", type: "tool_call", tool: "view_image" } },
               { type: "item.completed", item: { id: "i5", type: "file_change", changes: [{ path: "/work/b/scene.jpg" }] } }], true);
    await attendre("Nouveaux événements suivis en direct", `(() => { const d = ${cadre};
      const t = d.querySelector('.ct-lignes').textContent;
      return /commande terminée/.test(t) && /view_image/.test(t) && /scene.jpg/.test(t); })()`);
    const texte = await evalCadre(`document.querySelector('.ct-lignes').textContent`);
    controle("Aucun secret, aucun raisonnement interne", !/secret123/.test(texte) && !/RAISONNEMENT-PRIVE/.test(texte) &&
      /masqué/.test(texte));
    const heures = await evalCadre(`[...document.querySelectorAll('.ct-lignes .ct-h')].map(e=>e.textContent)`);
    controle("Événements horodatés (HH:MM:SS)", heures.length >= 3 && heures.some(h => /^\d\d:\d\d:\d\d$/.test(h)));
    await capture("actif");
  } finally {
    arreterFauxRun(pid);
  }

  // 4. Fin distincte, puis attente
  await attendre("Fin du run affichée", `(() => { const d = ${cadre};
    return d.querySelector('#codex-terminal').dataset.etat === 'fin' &&
      /run terminé/.test(d.querySelector('.ct-lignes').textContent); })()`);
  await capture("fin");
  rmSync(FICHIER, { force: true });
  if (serveurProc) { try { process.kill(serveurProc.pid, "SIGTERM"); } catch {} serveurProc = null; }
  try { process.kill(pid, "SIGTERM"); } catch {}
  await attendre("Attente affichée quand plus aucun run", `(() => { const d = ${cadre};
    return d.querySelector('#codex-terminal').dataset.etat === 'attente'; })()`);
  await capture("attente");

  // 5. Déconnexion distincte puis retour (le client seul est coupé)
  await p.eval(`(() => { const w = ${cadre}.defaultView; w.__fetch = w.fetch;
    w.fetch = (u, o) => (String(u).includes('/api/atelier/terminal') ? Promise.reject(new Error('banc coupé')) : w.__fetch(u, o)); return true; })()`);
  await attendre("Déconnexion signalée", `(() => { const d = ${cadre};
    return d.querySelector('#codex-terminal').dataset.etat === 'deconnecte' &&
      /RECONNEXION/i.test(d.querySelector('.ct-etat').textContent); })()`);
  await capture("deconnexion");
  await p.eval(`(() => { const w = ${cadre}.defaultView; w.fetch = w.__fetch; return true; })()`);
  await attendre("Retour à un état réel après reconnexion", `(() => { const d = ${cadre};
    const e = d.querySelector('#codex-terminal').dataset.etat;
    return ['attente', 'fin', 'actif'].includes(e); })()`, 20000);

  // 6. Repli au clic
  await p.eval(`(() => { const d = ${cadre}; d.querySelector('.ct-tete').click(); return true; })()`);
  await attendre("Replié de nouveau", `(() => { const d = ${cadre};
    return d.querySelector('#codex-terminal').dataset.ouvert === '0' && d.querySelector('.ct-corps').hidden; })()`);
  await sleep(300);
  const r2 = await rect("#codex-terminal");
  controle("Replié : retour au bandeau compact", r2 && r2.h < 48);
  await capture("replie-fin");

  // 7. Accès refusés (jamais de données pour un jeton de service ou sans session)
  const sansSession = await fetch(BASE + "/api/atelier/terminal");
  controle("Sans session : 401", sansSession.status === 401);
  const agent = await fetch(BASE + "/api/atelier/terminal", { headers: { "X-MC-Token": TOKEN } });
  controle("Jeton de service (agent) : 403", agent.status === 403);
  const mauvaisCurseur = await fetch(BASE + "/api/atelier/terminal?curseur=abc", { headers: { Cookie: await cookieSession() } });
  controle("Curseur invalide : 409", mauvaisCurseur.status === 409);

  // 8. Ouverture depuis l'ordinateur astra cli du monde réel (panneau agent)
  controle("Terminal pilotable depuis l’ordinateur astra cli (API AtelierTerminal)", await evalCadre(
    `typeof window.AtelierTerminal === 'object' && typeof AtelierTerminal.ouvrir === 'function'`));
  await p.eval(`(() => { const w = ${cadre}.defaultView; w.AtelierTerminal.ouvrir(); return true; })()`);
  await attendre("Réouverture par l’API (accessible depuis l’ordinateur)", `(() => { const d = ${cadre};
    return d.querySelector('#codex-terminal').dataset.ouvert === '1'; })()`);
}

// Un Chrome par format : un onglet laissé ouvert passerait en arrière-plan, et Chrome
// étrangle alors les minuteries (sondage du terminal espacé à ~1/min).
for (const mobile of [false, true]) {
  const browser = await launch(9300 + Math.floor(Math.random() * 200));
  try {
    const p = await newPage(browser.port, mobile ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 });
    try {
      await parcours(p, mobile);
      const erreurs = p.consoleErrors().filter(e => !/favicon/.test(e));
      assert.deepEqual(erreurs, [], "Aucune erreur console");
      console.log("✓", mobile ? "mobile" : "bureau", "console propre");
    } finally { p.close(); }
  } finally { browser.close(); }
}
console.log("BANC TERMINAL OK");
