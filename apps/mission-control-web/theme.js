"use strict";
// Thème : l'attribut data-theme de <html> choisit un jeu de variables (theme.css). Chargé dans <head>, avant le premier rendu,
// pour éviter tout clignotement. Le choix reste sur l'appareil (localStorage). Thème par défaut : « atlas » (aucun attribut).
(function (root) {
  const KEY = "arpagona.theme";
  // Pour brancher un thème : ajouter son nom ici et son bloc :root[data-theme="nom"] dans theme.css.
  const THEMES = [{ id: "atlas", label: "Atlas (par défaut)" }, { id: "sobre", label: "Sobre" }];
  const ids = () => THEMES.map(t => t.id);
  const pick = value => (ids().includes(value) ? value : "atlas");
  function apply(doc, value) {
    const id = pick(value);
    if (id === "atlas") doc.documentElement.removeAttribute("data-theme"); else doc.documentElement.setAttribute("data-theme", id);
    return id;
  }
  function restore(storage) { try { return pick(storage.getItem(KEY)); } catch (e) { return "atlas"; } }
  function remember(storage, value) { try { storage.setItem(KEY, pick(value)); } catch (e) {} }
  const api = { THEMES, KEY, pick, apply, restore, remember };
  root.ArpagonaTheme = api;
  if (typeof document !== "undefined" && typeof localStorage !== "undefined") apply(document, restore(localStorage));
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
