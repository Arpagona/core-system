/* Navigation : une page à la fois. Aucun effet réseau. */
const Navigation = (() => {
  // Les écrans du noyau : toujours là, dans cet ordre. Les modules s'ajoutent après (docs/MODULES.md).
  const VIEWS = ["chat", "kanban", "missions", "tasks", "reports", "relances", "memoire", "drafts", "engagements", "audit", "settings"];
  const KEY = "arpagona.vue", DENSITY = "arpagona.densite";
  const MODULE_ID = /^[a-z0-9][a-z0-9-]{0,39}$/;
  // Écrans personnels (Compta, PDCA, Stratégie) : acceptés seulement si le serveur les accorde au compte (/api/me → perso).
  const PERSO = ["pdca", "pilotage", "compta"];
  let moduleViews = [], persoViews = [];
  // Ce que /api/modules a rendu → les écrans de modules affichables. Tout ce qui est douteux est écarté.
  function fromModules(list) {
    if (!Array.isArray(list)) return [];
    const seen = new Set();
    const out = [];
    for (const m of list) {
      if (!m || m.statut !== "actif" || typeof m.id !== "string" || !MODULE_ID.test(m.id) || VIEWS.includes(m.id) || seen.has(m.id)) continue;
      if (typeof m.titre !== "string" || !m.titre.trim()) continue;
      if (typeof m.ecran !== "string" || !m.ecran.startsWith("/modules/" + m.id + "/")) continue;
      seen.add(m.id);
      out.push({ view: "module-" + m.id, id: m.id, titre: m.titre.trim().slice(0, 40),
        groupe: (typeof m.groupe === "string" && m.groupe.trim()) ? m.groupe.trim().slice(0, 40) : "Modules", ecran: m.ecran });
    }
    return out;
  }
  function setModules(entries) { moduleViews = (entries || []).map(e => e.view); }
  function setPerso(list) { persoViews = Array.isArray(list) ? PERSO.filter(v => list.includes(v)) : []; }
  function all() { return VIEWS.concat(persoViews, moduleViews); }
  function pick(value) { return all().includes(value) ? value : "chat"; }
  function remember(storage, view) { try { storage.setItem(KEY, pick(view)); } catch (e) {} }
  function restore(storage) { try { return pick(storage.getItem(KEY)); } catch (e) { return "chat"; } }
  function density(value) { return value === "compact" ? "compact" : "confort"; }
  function densityClass(value) { return "densite-" + density(value); }
  function rememberDensity(storage, value) { try { storage.setItem(DENSITY, density(value)); } catch (e) {} }
  function restoreDensity(storage) { try { return density(storage.getItem(DENSITY)); } catch (e) { return "confort"; } }
  return { VIEWS, PERSO, all, fromModules, setModules, setPerso, pick, remember, restore, density, densityClass, rememberDensity, restoreDensity };
})();
if (typeof module !== "undefined") module.exports = Navigation;
