// Comptes rendus : rendu DOM minimal, état vide, échappement. Données synthétiques.
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const src=fs.readFileSync(__dirname+'/../../apps/mission-control-web/comptes-rendus.js','utf8');
const html=fs.readFileSync(__dirname+'/../../apps/mission-control-web/index.html','utf8');

test('la vue, l\'onglet et le script existent dans index.html',()=>{
  assert.match(html,/data-view="reports"/);
  assert.match(html,/id="view-reports"/);
  assert.match(html,/comptes-rendus\.js/);
});
test('le script ne pose aucun style inline ni ressource externe',()=>{
  assert.doesNotMatch(src,/\.style\.|style=|https?:\/\//);
});
test('le texte passe par markdown.js (échappé) ou par textContent, jamais par innerHTML brut',()=>{
  assert.match(src,/body\.innerHTML = MC\.renderMarkdown/);
  assert.equal((src.match(/innerHTML/g)||[]).length,1);
});
test('état vide : message propre et bouton « plus ancien » caché',()=>{
  assert.match(src,/Aucun compte rendu pour l'instant/);
  assert.match(src,/next\.hidden = !data\.suite/);
});
