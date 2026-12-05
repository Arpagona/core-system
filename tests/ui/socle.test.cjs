// Socle d'interface : Markdown sûr, thèmes par variables, CSP (aucun style en ligne, aucune ressource externe ou data:).
const { test } = require("node:test"), assert = require("node:assert/strict"), fs = require("node:fs"), path = require("node:path");
const WEB = path.resolve(__dirname, "../../apps/mission-control-web");
const read = f => fs.readFileSync(path.join(WEB, f), "utf8");
const { renderMarkdown } = require(path.join(WEB, "markdown.js"));
const Theme = require(path.join(WEB, "theme.js"));

test("Markdown : titres, gras, listes, code", () => {
  const html = renderMarkdown("# Titre\n\nUn **gras** et `code`.\n\n- a\n- b\n\n1. x\n2. y");
  assert.match(html, /<h1>Titre<\/h1>/); assert.match(html, /<strong>gras<\/strong>/); assert.match(html, /<code>code<\/code>/);
  assert.match(html, /<ul><li>a<\/li><li>b<\/li><\/ul>/); assert.match(html, /<ol><li>x<\/li><li>y<\/li><\/ol>/);
});
test("Markdown : tout HTML du texte est échappé", () => {
  const html = renderMarkdown('<script>alert(1)</script> <img src=x onerror="alert(2)"> `<b>`\n```\n<i>bloc</i>\n```');
  assert.ok(!/<script|<img|<i>|<b>/.test(html), html);
  assert.match(html, /&lt;script&gt;/); assert.match(html, /&lt;i&gt;bloc&lt;\/i&gt;/);
});
test("Markdown : liens http(s) seulement, javascript: reste du texte", () => {
  assert.match(renderMarkdown("[ok](https://exemple.invalid/a)"), /<a href="https:\/\/exemple.invalid\/a" target="_blank" rel="noopener noreferrer">ok<\/a>/);
  assert.ok(!/<a /.test(renderMarkdown("[x](javascript:alert(1))")));
  assert.ok(!/<a [^>]*"[^>]*onclick/.test(renderMarkdown('[x](https://a.invalid/" onclick="y)')));
});
test("Markdown : MEDIA: image → route /api/media du compte ; autre type et chemin relatif restent du texte", () => {
  const html = renderMarkdown("Voici MEDIA:/srv/agent/out/a b.png puis MEDIA:/srv/agent/out/c.png et MEDIA:/srv/x/rapport.pdf et MEDIA:relatif.png");
  assert.match(html, /<img class="msg-media" src="\/api\/media\?path=%2Fsrv%2Fagent%2Fout%2Fc\.png"/);
  assert.equal((html.match(/<img /g) || []).length, 1);   // « a b.png » : le chemin s'arrête à l'espace, pas une image
  assert.match(html, /MEDIA:\/srv\/x\/rapport\.pdf/); assert.ok(!html.includes("/api/file"));
});
test("Markdown : un NUL du texte ne forge pas de marqueur interne", () => {
  assert.doesNotThrow(() => renderMarkdown("avant \u0000M0\u0000 \u0000C0\u0000 après"));
  assert.ok(!renderMarkdown("\u0000M0\u0000").includes("\u0000"));
});
test("Markdown : nom d'image malicieux échappé dans l'attribut", () => {
  const html = renderMarkdown('MEDIA:/a/x"onerror="y.png');
  assert.ok(!/<img/.test(html), html);   // le guillemet interrompt le chemin : pas d'image, pas d'attribut forgé
});

test("thème : valeur inconnue → atlas ; atlas retire l'attribut ; sobre le pose", () => {
  assert.equal(Theme.pick("n'importe quoi"), "atlas"); assert.equal(Theme.pick(null), "atlas"); assert.equal(Theme.pick("sobre"), "sobre");
  const attrs = new Map(), doc = { documentElement: { setAttribute: (k, v) => attrs.set(k, v), removeAttribute: k => attrs.delete(k) } };
  Theme.apply(doc, "sobre"); assert.equal(attrs.get("data-theme"), "sobre");
  Theme.apply(doc, "atlas"); assert.equal(attrs.has("data-theme"), false);
  Theme.apply(doc, '"><x'); assert.equal(attrs.has("data-theme"), false);
});
test("thème : stockage mémorisé, stockage cassé → atlas", () => {
  const m = new Map(), st = { getItem: k => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)) };
  Theme.remember(st, "sobre"); assert.equal(Theme.restore(st), "sobre");
  Theme.remember(st, "xx"); assert.equal(Theme.restore(st), "atlas");
  assert.equal(Theme.restore({ getItem() { throw new Error("privé"); } }), "atlas");
});

const declared = css => new Set([...css.matchAll(/(--[a-z0-9-]+)\s*:/g)].map(m => m[1]));
test("thème : chaque variable utilisée est définie par défaut dans theme.css", () => {
  const theme = read("theme.css"), base = theme.slice(0, theme.indexOf(':root[data-theme="sobre"]'));
  const defined = declared(base);
  const local = new Set(["--safe-top", "--bar-h"]);   // variables techniques définies dans socle.css
  const used = new Set();
  for (const f of ["style.css", "socle.css"]) for (const m of read(f).matchAll(/var\((--[a-z0-9-]+)/g)) used.add(m[1]);
  for (const v of used) assert.ok(defined.has(v) || local.has(v) || declared(read("socle.css")).has(v), "variable non définie : " + v);
});
test("thème : un thème ne redéfinit que des variables connues", () => {
  const theme = read("theme.css"), defined = declared(theme.slice(0, theme.indexOf(':root[data-theme="sobre"]')));
  for (const v of declared(theme)) assert.ok(defined.has(v), "variable de thème inconnue : " + v);
  for (const t of Theme.THEMES) if (t.id !== "atlas") assert.ok(theme.includes(':root[data-theme="' + t.id + '"]'), "bloc manquant : " + t.id);
});
test("thème par défaut : valeurs d'origine d'Atlas conservées", () => {
  const theme = read("theme.css");
  for (const frag of ["--bg:#0f172a", "--panel:#131b2e", "--ink:#f3f5fc", "--accent:#4cd7f6", "--bar-bg:#fff", "--bar-ink:#0f172a", "--r-l:18px", "--r-pill:999px"])
    assert.ok(theme.includes(frag), frag);
});
test("CSP : aucun style en ligne, aucune ressource externe ni data: dans l'interface", () => {
  const html = read("index.html");
  assert.ok(!/\sstyle\s*=/.test(html)); assert.ok(!/<style/i.test(html)); assert.ok(!/<script(?![^>]*\ssrc=)/i.test(html));
  for (const f of ["style.css", "socle.css", "theme.css"]) {
    const css = read(f);
    assert.ok(!/url\(\s*["']?(?:https?:|\/\/|data:)/i.test(css), f + " : url externe ou data:");
    assert.ok(!/@import|@font-face/.test(css), f);
  }
  for (const f of ["app.js", "markdown.js", "theme.js", "bandeau.js", "composer-menu.js"]) assert.ok(!/\.style\.|setAttribute\(\s*["']style/.test(read(f)), f + " : style en ligne");
});
test("chaque fichier du socle est dans la liste d'empreinte d'interface (rechargement après déploiement)", () => {
  const server = fs.readFileSync(path.resolve(__dirname, "../../services/arpagona-api/arpagona_api/server.py"), "utf8");
  const block = server.slice(server.indexOf("UI_FILES = ("), server.indexOf(")", server.indexOf("UI_FILES = (")));
  for (const f of ["theme.css", "socle.css", "theme.js", "markdown.js", "bandeau.js", "composer-menu.js", "send.svg"]) assert.ok(block.includes('"' + f + '"'), f);
});
