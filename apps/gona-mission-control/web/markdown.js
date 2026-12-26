"use strict";
// Markdown minimal, sûr : tout le texte est échappé avant d'ajouter nos balises.
(function (root) {
  const ENTITIES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const MEDIA = /MEDIA:((?:\/|~\/)[^\s<>"']+?\.(?:png|jpe?g|gif|webp|bmp))/gi;
  const AUDIO = /MEDIA:((?:\/|~\/)[^\s<>"']+?\.(?:mp3|wav|m4a|ogg))/gi;
  const FILE = /MEDIA:((?:\/|~\/)[^\s<>"']+?\.(?:apk|pdf|zip|txt|md|csv|json|stl|3mf|step|stp|docx|xlsx|pptx|mp3|mp4|gcode|log|html|tsv|ya?ml|wav|m4a|ogg|gz|7z|svg|odt|ods))/gi;
  const esc = s => String(s).replace(/[&<>"']/g, c => ENTITIES[c]);

  // Nom lisible d'un extrait : A, B, Estelle standard, Estelle travaillée ; autres fichiers : nom sans extension.
  const AUDIO_NAMES = { "a_qwen3_tts": "A — Qwen3-TTS", "b_parler_tts": "B — Parler-TTS", "estelle_standard": "Estelle standard", "estelle_travaillee": "Estelle travaillée" };
  function audioLabel(file) {
    const base = String(file).replace(/\.[^.]+$/, "");
    return AUDIO_NAMES[base.toLowerCase()] || base.replace(/[_-]+/g, " ");
  }

  function inlineText(text) {
    const media = [];
    let s = String(text).replace(MEDIA, (_, p) => {
      media.push(p);
      return "\u0000M" + (media.length - 1) + "\u0000";
    });
    const sounds = [];
    s = s.replace(AUDIO, (_, p) => { sounds.push(p); return "\u0000A" + (sounds.length - 1) + "\u0000"; });
    const files = [];
    s = s.replace(FILE, (_, p) => { files.push(p); return "\u0000F" + (files.length - 1) + "\u0000"; });
    s = esc(s);
    s = s.replace(/\u0000F(\d+)\u0000/g, (_, i) => {
      const p = files[+i];
      return '<a class="msg-file" href="/api/file?path=' + encodeURIComponent(p) + '" download>📎 ' + esc(p.split("/").pop()) + '</a>';
    });
    // Son : lecteur intégré (lecture directe sur téléphone) + lien de téléchargement de secours
    s = s.replace(/\u0000A(\d+)\u0000/g, (_, i) => {
      const p = sounds[+i], q = encodeURIComponent(p), file = p.split("/").pop(), name = esc(file);
      // Boutons Ryzen : cachés tant que le serveur ne confirme pas (propriétaire, Ryzen) ; le lecteur local reste intact.
      return '<span class="msg-audio" data-audio-path="' + esc(p) + '"><span class="msg-audio-name" title="' + name + '">🔊 ' + esc(audioLabel(file)) + '</span><audio controls preload="metadata" src="/api/file?inline=1&path=' + q + '"></audio>' +
        '<span class="msg-ryzen"><button type="button" class="ryzen-play" data-ryzen="play">▶ Lire sur Ryzen</button>' +
        '<button type="button" class="ryzen-stop" data-ryzen="stop" disabled>■ Arrêter</button><span class="ryzen-msg" role="status" aria-live="polite"></span></span>' +
        '<a class="msg-file" href="/api/file?path=' + q + '" download>📎 ' + name + '</a></span>';
    });
    s = s.replace(/\u0000M(\d+)\u0000/g, (_, i) =>
      '<img class="msg-media" src="/api/media?path=' + encodeURIComponent(media[+i]) + '" alt="' + esc(media[+i].split("/").pop()) + '" title="Agrandir" tabindex="0" role="button" loading="lazy">');
    // Liens : mis à l'abri (marqueurs) avant la mise en forme, pour que ** _ ~~ ne touchent jamais un href ni n'imbriquent un lien.
    const links = [];
    const keep = html => { links.push(html); return "\u0000L" + (links.length - 1) + "\u0000"; };
    const emph = x => x.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>").replace(/~~([^~]+)~~/g, "<del>$1</del>")
      .replace(/(^|[\s(])\*([^*\n]+)\*(?=$|[\s).,!?:;])/g, "$1<em>$2</em>").replace(/(^|[\s(])_([^_\n]+)_(?=$|[\s).,!?:;])/g, "$1<em>$2</em>");
    s = s.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
      (_, label, url) => keep('<a href="' + url + '" target="_blank" rel="noopener noreferrer">' + emph(label) + "</a>"));
    // adresse nue https:// : lien cliquable (jamais javascript: ni data:) ; passe unique, ponctuation finale retirée sans retour arrière
    s = s.replace(/(^|[\s(])(https?:\/\/[^\s<>()\u0000]+)/g, (_, pre, url) => {
      let end = url.length;
      while (end > 8 && ".,;:!?*_~".includes(url[end - 1])) end--;
      const u = url.slice(0, end);
      return pre + keep('<a href="' + u + '" target="_blank" rel="noopener noreferrer">' + u + "</a>") + url.slice(end);
    });
    s = emph(s);
    s = s.replace(/\u0000L(\d+)\u0000/g, (_, i) => links[+i]);
    return s;
  }

  function inline(text) {
    const codes = [];
    const masked = String(text).replace(/`([^`]*)`/g, (_, c) => {
      codes.push(c); return "\u0000C" + (codes.length - 1) + "\u0000";
    });
    return inlineText(masked).replace(/\u0000C(\d+)\u0000/g,
      (_, i) => "<code>" + esc(codes[+i]) + "</code>");
  }

  const TABLE_SEP = /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$/;
  const cells = line => line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map(c => c.trim());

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
      if (line.includes("|") && i + 1 < lines.length && lines[i + 1].includes("-") && TABLE_SEP.test(lines[i + 1])) {
        flush();
        const head = cells(line), rows = [];
        i += 2;
        while (i < lines.length && lines[i].trim() && lines[i].includes("|")) rows.push(cells(lines[i++]));
        const cols = Math.max(head.length, ...rows.map(r => r.length));   // aucune cellule perdue si une ligne est plus large que l'en-tête
        const pad = r => Array.from({ length: cols }, (_, k) => r[k] || "");
        out.push('<div class="md-table"><table><thead><tr>' + pad(head).map(c => "<th>" + inline(c) + "</th>").join("") + "</tr></thead><tbody>"
          + rows.map(r => "<tr>" + pad(r).map(c => "<td>" + inline(c) + "</td>").join("") + "</tr>").join("") + "</tbody></table></div>");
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
      const a = document.createElement("a"); a.className = "msg-file"; a.textContent = "🖼 " + (t.alt || "image") + " (indisponible)";
      a.href = t.src.replace("/api/media", "/api/file"); a.setAttribute("download", ""); t.replaceWith(a);
    }, true);
  }

  root.renderMarkdown = renderMarkdown;
  root.MC = root.MC || {};
  root.MC.renderMarkdown = renderMarkdown;
  if (typeof module !== "undefined" && module.exports) module.exports = { renderMarkdown };
})(typeof window !== "undefined" ? window : globalThis);
