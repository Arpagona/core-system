"use strict";
// Markdown minimal, sûr : tout le texte est échappé avant d'ajouter nos balises.
(function (root) {
  const ENTITIES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = s => String(s).replace(/[&<>"']/g, c => ENTITIES[c]);
  // Une passe sur la source brute. On n'interprète jamais le HTML qui vient d'être généré.
  const INLINE = /`([^`\n]*)`|MEDIA:(\/[^\s<>"'`]+?\.(?:png|jpe?g|gif|webp|bmp))(?=$|[\s),;!?]|\.(?:\s|$))|\[([^\]\n]+)\]\((https?:\/\/[^\s<>"'()]+)\)|\*\*([^*\n]+)\*\*|~~([^~\n]+)~~|\*([^*\n]+)\*|_([^_\n]+)_/gi;
  function inline(text) {
    text = String(text).replace(/\u0000/g, "\ufffd");
    let cursor = 0, html = "";
    for (const m of text.matchAll(INLINE)) {
      html += esc(text.slice(cursor, m.index));
      const [, code, path, label, link, strong, del, em, underscore] = m;
      if (code !== undefined) html += `<code>${esc(code)}</code>`;
      else if (path !== undefined) {
        const name = esc(path.split("/").pop());
        const url = "/api/media?path=" + encodeURIComponent(path.toWellFormed());
        html += `<img class="msg-media" src="${esc(url)}" alt="${name}" title="Agrandir" tabindex="0" role="button" loading="lazy">`;
      } else if (link !== undefined) html += `<a href="${esc(link)}" target="_blank" rel="noopener noreferrer">${esc(label)}</a>`;
      else if (strong !== undefined) html += `<strong>${esc(strong)}</strong>`;
      else if (del !== undefined) html += `<del>${esc(del)}</del>`;
      else html += `<em>${esc(em ?? underscore)}</em>`;
      cursor = m.index + m[0].length;
    }
    return html + esc(text.slice(cursor));
  }

  function renderMarkdown(source) {
    if (source == null) return "";
    const lines = String(source).replace(/\r\n?/g, "\n").split("\n");
    const out = [];
    let para = [];
    let i = 0;
    const flush = () => {
      if (!para.length) return;
      out.push("<p>" + para.map(inline).join("<br>") + "</p>");
      para = [];
    };
    while (i < lines.length) {
      const line = lines[i];
      const fence = /^\s*```/.exec(line);
      if (fence) {
        flush();
        i++;
        const code = [];
        while (i < lines.length && !/^\s*```/.test(lines[i])) code.push(lines[i++]);
        if (i < lines.length) i++;
        out.push("<pre><code>" + esc(code.join("\n")) + "</code></pre>");
        continue;
      }
      if (!line.trim()) {
        flush();
        i++;
        continue;
      }
      const heading = /^(#{1,6})\s+(.*)$/.exec(line);
      if (heading) {
        flush();
        const n = heading[1].length;
        out.push("<h" + n + ">" + inline(heading[2]) + "</h" + n + ">");
        i++;
        continue;
      }
      if (/^\s*(?:---+|\*\*\*+)\s*$/.test(line)) {
        flush();
        out.push("<hr>");
        i++;
        continue;
      }
      if (/^\s*>/.test(line)) {
        flush();
        const quote = [];
        while (i < lines.length && /^\s*>/.test(lines[i])) {
          quote.push(lines[i].replace(/^\s*>\s?/, ""));
          i++;
        }
        out.push("<blockquote>" + quote.map(inline).join("<br>") + "</blockquote>");
        continue;
      }
      const bullet = /^\s*([-*+]|\d+\.)\s+/.exec(line);
      if (bullet) {
        flush();
        const ordered = /\d/.test(bullet[1]);
        const items = [];
        while (i < lines.length) {
          const item = /^\s*([-*+]|\d+\.)\s+(.*)$/.exec(lines[i]);
          if (!item) break;
          items.push("<li>" + inline(item[2]) + "</li>");
          i++;
        }
        const tag = ordered ? "ol" : "ul";
        out.push("<" + tag + ">" + items.join("") + "</" + tag + ">");
        continue;
      }
      para.push(line);
      i++;
    }
    flush();
    return out.join("");
  }

  // Images du fil : clic = plein écran ; image illisible = pastille avec le nom (jamais d'icône cassée muette).
  if (typeof document !== "undefined") {
    let box = null;
    const open = img => {
      if (!box) {
        box = document.createElement("dialog"); box.className = "media-lightbox";
        box.innerHTML = '<button type="button" class="media-close" aria-label="Fermer">×</button><img alt="">';
        box.addEventListener("click", () => box.close());
        document.body.appendChild(box);
      }
      const big = box.querySelector("img"); big.src = img.currentSrc || img.src; big.alt = img.alt || "";
      if (!box.open) box.showModal();
    };
    document.addEventListener("click", e => { const t = e.target; if (t && t.matches && t.matches("img.msg-media")) open(t); });
    document.addEventListener("keydown", e => {
      const t = e.target; if ((e.key === "Enter" || e.key === " ") && t && t.matches && t.matches("img.msg-media")) { e.preventDefault(); open(t); }
    });
    document.addEventListener("error", e => {
      const t = e.target; if (!t || !t.matches || !t.matches("img.msg-media")) return;
      const a = document.createElement("span"); a.className = "msg-file"; a.textContent = "🖼 " + (t.alt || "image") + " (indisponible)"; t.replaceWith(a);
    }, true);
  }

  root.renderMarkdown = renderMarkdown;
  root.MC = root.MC || {};
  root.MC.renderMarkdown = renderMarkdown;
  if (typeof module !== "undefined" && module.exports) module.exports = { renderMarkdown };
})(typeof window !== "undefined" ? window : globalThis);
