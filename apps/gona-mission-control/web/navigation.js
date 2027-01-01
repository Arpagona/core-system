/* Navigation : une page à la fois. Aucun effet réseau. */
const Navigation = (() => {
  const VIEWS = ["chat", "kanban", "tasks", "reports", "relances", "memoire", "pdca", "pilotage", "compta", "candidatures", "freelance", "marche", "navigateur", "gonaphone", "atelier", "missions", "engagements", "audit", "settings"];
  const KEY = "arpagona.vue", DENSITY = "arpagona.densite";
  function pick(value) { return VIEWS.includes(value) ? value : "chat"; }
  function remember(storage, view) { try { storage.setItem(KEY, pick(view)); } catch (e) {} }
  function restore(storage) { try { return pick(storage.getItem(KEY)); } catch (e) { return "chat"; } }
  function density(value) { return value === "compact" ? "compact" : "confort"; }
  function densityClass(value) { return "densite-" + density(value); }
  function rememberDensity(storage, value) { try { storage.setItem(DENSITY, density(value)); } catch (e) {} }
  function restoreDensity(storage) { try { return density(storage.getItem(DENSITY)); } catch (e) { return "confort"; } }
  return { VIEWS, pick, remember, restore, density, densityClass, rememberDensity, restoreDensity };
})();
if (typeof module !== "undefined") module.exports = Navigation;
