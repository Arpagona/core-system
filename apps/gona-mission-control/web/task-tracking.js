/* Shared presentation for explicit background-task plans (GONA and Atlas). */
const TaskTracking = (() => {
  const el = (tag, text, cls) => {
    const n = document.createElement(tag);
    if (text) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  };
  const unknown = 'Progression non renseignée';
  // Dernier ratio affiché par clé : la barre repart de la valeur précédente, jamais d'une valeur inventée.
  const shown = new Map();
  const calm = () => !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);
  function meter(plan, key) {
    const wrap = el('div', '', 'tracking-meter');
    if (!plan?.steps?.length) { wrap.textContent = unknown; return wrap; }
    const done = plan.steps.filter(s => s.done === true).length;
    const text = `${done} ${done > 1 ? 'étapes' : 'étape'} sur ${plan.steps.length}`;
    const progress = el('progress', '', 'tracking-native'); progress.max = plan.steps.length; progress.value = done;
    progress.setAttribute('aria-label', text);
    const ratio = done / plan.steps.length;
    const bar = el('div', '', 'tracking-bar'), fill = el('i'); bar.setAttribute('aria-hidden', 'true'); bar.append(fill);
    const before = key && shown.has(key) ? shown.get(key) : ratio;
    fill.style.transform = `scaleX(${calm() ? ratio : before})`;
    if (key) shown.set(key, ratio);
    if (!calm() && before !== ratio) {
      fill.classList.add('tracking-gain');
      requestAnimationFrame(() => requestAnimationFrame(() => { fill.style.transform = `scaleX(${ratio})`; }));
      setTimeout(() => fill.classList.remove('tracking-gain'), 1000);
    }
    wrap.append(el('span', text), progress, bar);
    return wrap;
  }
  // Transition entre groupes (À toi / En cours / Terminé) : chaque carte glisse de sa place précédente (FLIP).
  // Seuls transform et opacity animent ; première apparition de la liste = aucun mouvement ; jamais bloquant.
  function flipStart(root, selector, keyOf) {
    const rects = new Map();
    for (const n of root.querySelectorAll(selector)) rects.set(keyOf(n), n.getBoundingClientRect());
    return {rects, selector, keyOf, first: rects.size === 0};
  }
  function flipEnd(root, snap) {
    if (!snap || snap.first || calm()) return 0;
    let moved = 0;
    for (const n of root.querySelectorAll(snap.selector)) {
      const old = snap.rects.get(snap.keyOf(n)), now = n.getBoundingClientRect();
      if (!old) { n.classList.add('sillage-monte'); setTimeout(() => n.classList.remove('sillage-monte'), 700); moved++; continue; }
      const dx = old.left - now.left, dy = old.top - now.top;
      if (Math.abs(dx) < 2 && Math.abs(dy) < 2) continue;
      moved++;
      n.style.transition = 'none'; n.style.transform = `translate3d(${dx}px,${dy}px,0)`; n.style.willChange = 'transform';
      requestAnimationFrame(() => requestAnimationFrame(() => {
        n.style.transition = 'transform 320ms var(--sillage-depart, cubic-bezier(.62,0,.08,1))'; n.style.transform = '';
        setTimeout(() => { n.style.transition = ''; n.style.willChange = ''; }, 360);
      }));
    }
    return moved;
  }
  const expanded = new Set();
  // Ordre des groupes : ce qui attend Thibaud d'abord, puis ce qui tourne, ce qui est bloqué côté GONA, ce qui attend son tour, ce qui est fini.
  const GROUPS = [
    ['Attend ton geste', t => t.state === 'waiting' || (!t.state && t.decision)],
    ['En cours', t => t.state === 'running' || t.state === 'unconfirmed'],
    ['Bloquée côté GONA', t => t.state === 'blocked'],
    ['Attend son tour', t => t.state === 'queued'],
    ['Échec ou arrêtée', t => t.state === 'failed' || t.state === 'stopped'],
    ['Terminées (24 h)', t => t.state === 'done' || t.state === 'partial' || t.closed === true],
  ];
  function list(root, tasks, open) {
    if (!tasks.length) { root.replaceChildren(el('p', 'Aucune tâche de fond pour le moment.', 'hint')); return; }
    const active = document.activeElement?.dataset.trackingTask || document.activeElement?.dataset.trackingToggle;
    const activeKind = document.activeElement?.dataset.trackingToggle ? 'trackingToggle' : 'trackingTask';
    const snap = flipStart(root, '.tracking-card', n => n.dataset.card);
    const placed = new Set();
    const sections = GROUPS.flatMap(([label, matches]) => {
      const entries = tasks.filter(t => !placed.has(t.id) && matches(t)); entries.forEach(t => placed.add(t.id));
      if (!entries.length) return [];
      const section = el('section', '', 'tracking-group'); section.append(el('h3', label));
      for (const t of entries) {
        const card = el('div', '', 'tracking-card'); card.dataset.card = t.id;
        const button = el('button', '', 'btn ghost tracking-tile'); button.type = 'button';
        button.dataset.trackingTask = t.id;
        const head = el('strong', t.title), state = el('span', t.label, t.state === 'waiting' ? 'tracking-ask' : 'hint');
        button.append(head, state);
        if (t.detail) button.append(el('span', t.detail, 'tracking-preview'));
        if (t.closed && t.result) button.append(el('span', t.result, 'hint'));
        if (t.closure) button.append(el('span', t.closure.text, t.closure.regularised ? 'closure-note' : 'closure-warn'));
        const summary = meter(t.progress, 'tile:' + t.id);
        // The text already conveys the same count to assistive technology.
        summary.querySelector('progress')?.setAttribute('aria-hidden', 'true'); button.append(summary);
        button.onclick = () => open(t.id); card.append(button);
        if (t.progress?.steps?.length) {
          const isOpen = expanded.has(t.id), panelId = 'tracking-more-' + t.id;
          const toggle = el('button', isOpen ? 'Masquer les étapes' : 'Voir les étapes', 'btn ghost tracking-toggle'); toggle.type = 'button';
          toggle.dataset.trackingToggle = t.id; toggle.setAttribute('aria-expanded', String(isOpen)); toggle.setAttribute('aria-controls', panelId);
          const panel = el('div', '', 'tracking-more'); panel.id = panelId; panel.hidden = !isOpen;
          if (isOpen) { detail(panel, t.progress, 'more:' + t.id); panel.querySelector('.tracking-meter')?.remove(); }
          toggle.onclick = () => {
            const now = !expanded.has(t.id); now ? expanded.add(t.id) : expanded.delete(t.id);
            toggle.setAttribute('aria-expanded', String(now)); toggle.textContent = now ? 'Masquer les étapes' : 'Voir les étapes';
            panel.hidden = !now;
            if (now) { detail(panel, t.progress, 'more:' + t.id); panel.querySelector('.tracking-meter')?.remove(); if (!calm()) { panel.classList.add('sillage-monte'); setTimeout(() => panel.classList.remove('sillage-monte'), 400); } }
          };
          card.append(toggle, panel);
        }
        section.append(card);
      }
      return [section];
    });
    root.replaceChildren(...sections);
    flipEnd(root, snap);
    if (active && !document.querySelector('#task-dialog[open]'))
      root.querySelector(`[data-${activeKind === 'trackingToggle' ? 'tracking-toggle' : 'tracking-task'}="${CSS.escape(active)}"]`)?.focus({preventScroll: true});
  }
  function detail(root, plan, key) {
    root.replaceChildren(meter(plan, key || 'fiche'));
    if (!plan?.steps?.length) return;
    const grid = el('div', '', 'tracking-plan');
    for (const [label, done, empty] of [['Fait', true, 'Aucune étape validée'], ['Reste', false, 'Aucune étape restante']]) {
      const box = el('div'); box.append(el('h4', label));
      const steps = plan.steps.flatMap((s, i) => s.done === done ? [el('li', `${i + 1}. ${s.label}`)] : []);
      if (steps.length) { const seq = el('ul'); seq.append(...steps); box.append(seq); }
      else box.append(el('p', empty, 'hint'));
      grid.append(box);
    }
    root.append(grid);
    if (plan.next) { const line = el('p'); line.append(el('strong', 'Prochaine action : '), document.createTextNode(plan.next)); root.append(line); }
    if (typeof plan.updated_at === 'number' && Number.isFinite(plan.updated_at)) {
      root.append(el('p', 'Plan mis à jour : ' + new Date(plan.updated_at * 1000).toLocaleString('fr-FR', {dateStyle:'short', timeStyle:'short'}), 'hint'));
    }
  }
  return {list, detail, flipStart, flipEnd};
})();
