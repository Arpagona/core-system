/* Shared presentation for explicit background-task plans (GONA and Atlas). */
const TaskTracking = (() => {
  const el = (tag, text, cls) => {
    const n = document.createElement(tag);
    if (text) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  };
  const unknown = 'Progression non renseignée';
  function meter(plan) {
    const wrap = el('div', '', 'tracking-meter');
    if (!plan?.steps?.length) { wrap.textContent = unknown; return wrap; }
    const done = plan.steps.filter(s => s.done === true).length;
    const text = `${done} ${done > 1 ? 'étapes' : 'étape'} sur ${plan.steps.length}`;
    const progress = el('progress'); progress.max = plan.steps.length; progress.value = done;
    progress.setAttribute('aria-label', text);
    wrap.append(el('span', text), progress);
    return wrap;
  }
  function list(root, tasks, open) {
    if (!tasks.length) { root.replaceChildren(el('p', 'Aucune tâche de fond pour le moment.', 'hint')); return; }
    const active = document.activeElement?.dataset.trackingTask;
    const groups = [['À confirmer', t => t.decision], ['Tâches ouvertes', t => !t.decision && !t.closed], ['Historique récent', t => t.closed]];
    const sections = groups.flatMap(([label, matches]) => {
      const entries = tasks.filter(matches); if (!entries.length) return [];
      const section = el('section', '', 'tracking-group'); section.append(el('h3', label));
      for (const t of entries) {
        const button = el('button', '', 'btn ghost tracking-tile'); button.type = 'button';
        button.dataset.trackingTask = t.id;
        button.append(el('strong', t.title), el('span', t.label, t.decision ? 'tracking-ask' : 'hint'));
        if (t.decision) button.append(el('span', t.decision.question, 'tracking-preview'));
        if (t.closure) button.append(el('span', t.closure.text, t.closure.regularised ? 'closure-note' : 'closure-warn'));
        const summary = meter(t.progress);
        // The text already conveys the same count to assistive technology.
        summary.querySelector('progress')?.setAttribute('aria-hidden', 'true'); button.append(summary);
        button.onclick = () => open(t.id); section.append(button);
      }
      return [section];
    });
    root.replaceChildren(...sections);
    if (active && !document.querySelector('#task-dialog[open]'))
      root.querySelector(`[data-tracking-task="${CSS.escape(active)}"]`)?.focus({preventScroll: true});
  }
  function detail(root, plan) {
    root.replaceChildren(meter(plan));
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
  return {list, detail};
})();
