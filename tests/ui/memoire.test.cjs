const test = require("node:test");
const assert = require("node:assert");
const V = require("../../apps/mission-control-web/memoire-view.js");

const facts = [
  { id: "1", zone: "perso", texte: "Camille paie à 45 jours", auteur: null, droits: { oublier: true, raison: "privé" }, souvenirs_meme_source: 2 },
  { id: "2", zone: "equipe", texte: "Livraison le jeudi", auteur: "bruno", droits: { oublier: false, raison: "Seuls l'auteur (bruno) et un administrateur peuvent modifier un fait d'équipe." }, souvenirs_meme_source: 0 },
];

test("filtre par portée et par texte, sans tenir compte des accents ni de la casse", () => {
  assert.equal(V.filterFacts(facts, "tout", "").length, 2);
  assert.deepEqual(V.filterFacts(facts, "perso", "").map(f => f.id), ["1"]);
  assert.deepEqual(V.filterFacts(facts, "tout", "LIVRAISON").map(f => f.id), ["2"]);
  assert.deepEqual(V.filterFacts(facts, "tout", "bruno").map(f => f.id), ["2"]);
  assert.equal(V.filterFacts(facts, "equipe", "45").length, 0);
});

test("résumé et raison du refus", () => {
  assert.equal(V.summary(facts), "1 souvenir privé · 1 souvenir d'équipe");
  assert.equal(V.reasonLine(facts[0]), "");
  assert.match(V.reasonLine(facts[1]), /bruno/);
});

test("l'avertissement d'oubli distingue privé et équipe", () => {
  assert.match(V.forgetWarning(facts[0]), /vous seul/);
  assert.match(V.forgetWarning(facts[1]), /équipe/);
  assert.match(V.forgetWarning(facts[1]), /définitive/);
});

test("la preuve affichée ne ment pas : non vérifié = avertissement, source conservée = avertissement", () => {
  const bad = V.proofLines({ verifie: false, source_supprimee: false, source_brute: "conservée : …" }, "oublier");
  assert.equal(bad[0][0], false);
  assert.equal(bad[1][0], false);
  const good = V.proofLines({ verifie: true, source_supprimee: true, souvenirs_emportes_avec_la_source: 2 }, "oublier");
  assert.equal(good[0][0], true);
  assert.match(good[1][1], /2 autre/);
  const fix = V.proofLines({ verifie: true, source_brute: "conservée : le texte brut contient encore l'ancienne formulation" }, "corriger");
  assert.equal(fix[1][0], false);
});
