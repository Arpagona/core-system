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
    ['Reportées', t => t.state === 'scheduled'],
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
  return {meter, list, detail, flipStart, flipEnd};
})();
// Poste de lecture : même instantané et mêmes actions que les fiches classiques.
const Suivi = (() => {
  const make = (tag, cls, text) => {
    const n = document.createElement(tag); n.className = cls;
    if (text) n.textContent = text;
    return n;
  };
  const button = (text, fn, cls = '') => {
    const n = make('button', 'sv-btn ' + cls, text); n.type = 'button'; n.onclick = fn; return n;
  };
  const fold = x => String(x || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const groups = {
    waiting: ['◆ À toi','ambre'], running: ['▶ En cours','cyan'], done: ['✓ Terminées','lime'],
    queued: ['◷ En file','iris'], blocked: ['! GONA bloquée','rose'], paused: ['! À vérifier','rose'],
    unconfirmed: ['◌ Sans nouvelles','ambre'], partial: ['◐ Incomplètes','ambre'],
    scheduled: ['◷ Reportées','iris'], failed: ['× Échecs','rose'], stopped: ['■ Arrêtées','gris']
  };
  // Certains anciens titres recopient la demande de décision, et certains résumés son historique.
  function subject(raw) {
    const title=String(raw || '').replace(/^(?:🗂️ )?(?:À toi|Proposition acceptée|Décision du compte rendu)\s*[—:-]\s*/i,'');
    if(!title.includes('?')) return title;
    const topic=title.split(/(?:\.\s+|\s+[—·]\s+)/).find(part=>!part.includes('?'));
    return topic || (/^(Activer|Ajouter|Créer|Publier|Lancer|Ouvrir) /i.test(title) ? title.split('?')[0].trim() : 'Décision dans À toi');
  }
  function plain(raw) {
    return String(raw || '').split(/(?<=[.!?])\s+/).filter(line=>
      !/[?]|répondre «|\b(?:ton oui|ton non|choix oui|choix non|worktree|gpt5|board gona|worker|t_?[a-f0-9]{8}|atoi-[a-f0-9]+)\b|\/home\/|~\//i.test(line)
    ).join(' ').replace(/\s*\(preuve relue\s*:[^)]*\)/gi,'').trim();
  }
  const views = new Map();
  const classic = () => localStorage.getItem('mc.classique') === '1';
  const pref = button('', () => {
    localStorage.setItem('mc.classique', classic() ? '0' : '1'); location.reload();
  });
  function settings() {
    const page = document.getElementById('view-settings');
    if (!page) return;
    pref.textContent = classic() ? 'Activer le nouveau suivi' : 'Rétablir les listes classiques';
    page.append(make('h3','','Tâches et comptes rendus'), pref);
  }
  // L'API existante contrôle la racine, l'extension et la taille. Aucun HTML du document n'est interprété.
  function documents(text) {
    const paths=new Set(), links=make('div','sv-tools sv-docs');
    const re=/(?:^|[\s`('"«:])((?:~\/|\/home\/[^/\s]+\/|reports\/)[^\n`<>"|?*]{1,450}?\.(?:pdf|md|txt|docx|xlsx|pptx|csv|zip|stl|3mf|step|mp4|mp3))(?=$|[\s`,;:)'"»\].])/gi;
    for(const m of String(text || '').matchAll(re)) {
      // Une référence peut être écrite « dossier/ (fichier.md, …) ».
      const path=m[1].replace(/\/\s+\((?=[^/]+$)/,'/');
      if(paths.has(path) || path.includes('/../')) continue;
      paths.add(path);
      const name=path.split('/').pop(), url='/api/file?path='+encodeURIComponent(path);
      const link=make('a','sv-btn','↓ '+name);link.href=url;link.download=name;
      links.append(link);
      if(/\.(md|txt|csv)$/i.test(name)) links.append(button('Aperçu · '+name,async()=>{
        const d=make('dialog','sv-palette'), body=make('pre','sv-text','Lecture…');
        d.append(button('Fermer',()=>d.close()),make('h3','',name),body);
        d.onclose=()=>d.remove(); document.body.append(d);d.showModal();
        try {
          const response=await fetch(url);
          if(!response.ok || !response.headers.get('Content-Disposition')?.includes('attachment')) throw Error();
          const blob=await response.blob();
          body.textContent=await blob.slice(0,100000).text()+(blob.size>100000?'\nSuite dans le fichier téléchargé.':'');
        } catch {body.textContent='Ce fichier n’est pas disponible.';}
      }));
    }
    return paths.size ? links : null;
  }
  function mount(view, root) {
    const reports = view === 'reports', page = root.closest('.page');
    const bar = make('div','sv-bar'), search = make('input','sv-search'),
      filters = make('div','sv-chips'), extra = make('div','sv-tools'),
      grid = make('div','sv-grid'), side = make('aside','sv-side'),
      info = make('span','sv-info');
    const s = {view,root,page,bar,filters,search,grid,side,info,items:[], chosen:'', flags:new Set(), reports};
    views.set(view,s); page.classList.add('sv');
    search.type = 'search'; search.placeholder = reports ? 'Chercher sur cette page…' : 'Chercher une tâche…';
    search.setAttribute('aria-label',search.placeholder); search.oninput = () => draw(s);
    info.setAttribute('role','status'); side.hidden = true;
    const key = 'mc.filtres.' + view;
    const saved = () => JSON.parse(localStorage.getItem(key) || '[]');
    function presets() {
      extra.replaceChildren(button('＋ Vue', () => {
        const name = prompt('Nom de la vue'); if (!name?.trim()) return;
        localStorage.setItem(key,JSON.stringify([{name,q:search.value,f:[...s.flags]},...saved().filter(x=>x.name!==name)].slice(0,8))); presets();
      }),button('Tout voir',()=>reset(s)), info);
      for (const x of saved()) {
        extra.append(button(x.name,()=>{ search.value=x.q; s.flags=new Set(x.f); draw(s); }),
          button('Retirer « '+x.name+' »',()=>{localStorage.setItem(key,JSON.stringify(saved().filter(y=>y.name!==x.name))); presets();}));
      }
    }
    presets();
    if(!reports) {
      const by=button('Par responsable',()=>{
        s.byPerson=!s.byPerson; by.textContent=s.byPerson?'Par état':'Par responsable'; draw(s);
      });
      bar.append(by);
    }
    if(reports) {
      const compact=button('Liste rapide',()=>{
        const on=page.classList.toggle('sv-compact');compact.textContent=on?'Cartes détaillées':'Liste rapide';
      });
      bar.append(compact);
    }
    bar.append(search,button('Commandes  ⌘ K',()=>palette(s)),button('Filtres +',()=>{extra.hidden=!extra.hidden;}));
    extra.hidden = true;
    page.querySelector('h2').after(bar,filters,extra); root.before(grid); grid.append(root,side);
    return s;
  }
  function reset(s) { s.flags.clear(); s.search.value=''; draw(s); }
  function close(s) {
    s.side.hidden=true; s.grid.classList.remove('split'); s.side.replaceChildren();
    s.root.querySelector('[aria-current=true]')?.removeAttribute('aria-current');
    s.chosen='';
  }
  function management(x,root) {
    root.replaceChildren();
    if(!x.manageable) return;
    if(x.can_retry) {
      root.append(button('Continuer avec une consigne',()=>manage(x,'continue')));
      if(x.status!=='scheduled') root.append(button('Reporter',()=>manage(x,'schedule')));
    } else root.append(make('p','hint','Arrêt protégé · reprise et report indisponibles.'));
    if(x.status!=='scheduled') root.append(button('Supprimer',()=>manage(x,'archive')));
  }
  function manage(x,op) {
    const d=make('dialog','sv-palette task-manage'), form=make('form'), msg=make('p','hint');
    const schedule=op==='schedule', archive=op==='archive';
    const title=archive?'Supprimer de la liste ?':schedule?'Reporter':'Continuer avec une consigne';
    d.setAttribute('aria-label',title); msg.setAttribute('role','status');
    form.append(make('h3','',title),make('strong','',x.title));
    if(x.atoi?.lot) form.append(make('p','hint','La demande dans « À toi » sera classée sans valider de choix.'));
    const choice=make('select','sv-search'), date=make('input','sv-search'), text=make('textarea','sv-search');
    if(archive) form.append(make('p','','La carte sera archivée. Tu pourras la restaurer.'));
    else if(schedule) {
      choice.setAttribute('aria-label','Reprise');
      for(const [label,value] of [['Demain à 9 h','1'],['Dans une semaine à 9 h','7'],['Date libre','date'],['Sans échéance','none']]) choice.add(new Option(label,value));
      date.type='datetime-local'; date.hidden=true; date.setAttribute('aria-label','Date et heure locales');
      choice.onchange=()=>{date.hidden=choice.value!=='date';date.required=!date.hidden;};
      form.append(choice,date);
    } else {
      text.placeholder='Ta consigne…'; text.setAttribute('aria-label','Consigne'); text.maxLength=8000; text.required=true;
      form.append(text);
    }
    const buttons=make('div','sv-tools'), cancel=button('Annuler',()=>d.close());
    const send=button(archive?'Archiver':schedule?'Confirmer le report':'Envoyer',null);send.type='submit';
    buttons.append(cancel,send);form.append(msg,buttons);d.append(form);
    form.onsubmit=async e=>{
      e.preventDefault();if(send.disabled)return;
      const body={task:x.task,lot:x.atoi?.lot};
      if(schedule && choice.value!=='none') {
        const when=choice.value==='date'?new Date(date.value):new Date();
        if(choice.value!=='date'){when.setDate(when.getDate()+Number(choice.value));when.setHours(9,0,0,0);}
        if(!(when>Date.now())){msg.textContent='Choisis une date future.';return;}
        body.until=when.toISOString();
      }
      if(op==='continue') body.text=text.value.trim();
      send.disabled=cancel.disabled=true;msg.textContent='Enregistrement…';
      try {
        const result=await api('/api/task/'+op,body);
        form.replaceChildren(make('strong','',x.title),make('p','',result.note));
        if(body.text) form.append(make('p','',body.text));
        if(schedule) form.append(make('p','',body.until?new Date(body.until).toLocaleString('fr-FR'):'Sans échéance'));
        const ok=button('Fermer',()=>d.close());form.append(ok);ok.focus();
        const view=views.get('tasks');
        if(view?.chosen===x.task) close(view);
        await Tasks.refresh();
      } catch(err){msg.textContent=err.message;send.disabled=cancel.disabled=false;}
    };
    d.onclose=()=>d.remove(); document.body.append(d);d.showModal();if(op==='continue')text.focus();
  }
  function preview(s,x,trigger,mouse,refresh=false) {
    const hadFocus=s.side.contains(document.activeElement);
    const side=s.side, back=button('← Liste',()=>{const id=trigger.dataset.id;close(s); ([...s.root.querySelectorAll('.sv-open')].find(n=>n.dataset.id===id) || s.search).focus();});
    s.root.querySelector('[aria-current=true]')?.removeAttribute('aria-current');
    trigger.setAttribute('aria-current','true'); s.chosen=x.task || x.key;
    s.grid.classList.add('split'); side.hidden=false; side.replaceChildren(back);
    if(s.reports) {
      const card=renderReportCard(x); side.append(card); window.Notifs?.read(x.key);
    } else {
      const actions=make('div','sv-tools');
      side.append(make('h3','',x.title),actions);
      management(x,actions);
      if(x.atoi?.etat==='atoi' || x.state==='waiting') actions.append(button('Ouvrir À toi',ouvrirAtoi));
      else if(['running','queued','blocked','paused','unconfirmed'].includes(x.state)) {
        if(x.state==='running') actions.append(button('Donner une consigne',()=>{
          openView('chat',false); Tasks.setTarget(x.task,x.title);
        }));
        if(x.can_stop ?? (x.conv || x.origin)) actions.append(button('Arrêter sans archiver',async e=>{
          const ok=await Tasks.stopTask(x.task,e.currentTarget);
          if(ok) close(s);
          else if(ok!==false) side.append(make('p','','Arrêt non confirmé. Actualise la liste.'));
        }));
      }
      if(x.state==='done') actions.append(button('Compte rendu',()=>openCard(x.task)));
      actions.append(button('Historique',()=>Tasks.openFiche(x.task)));
      if(x.detail && x.state!=='waiting') side.append(make('p','',x.detail));
      if(x.state==='done' && x.result && !/[?]|\/home\/|##|t_[0-9a-f]{8}/.test(x.result)) side.append(make('p','',x.result));
      const plan=make('div','tracking-plan'); TaskTracking.detail(plan,x.progress,'side:'+x.task); side.append(plan);
      if(x.parents?.length) for(const id of x.parents) {
        const parent=s.items.find(t=>t.task===id);
        side.append(button('Dépend de : '+(parent?.title || 'ouvrir la tâche'),()=>openCard(id)));
      }
    }
    if(mouse && !matchMedia('(prefers-reduced-motion: reduce)').matches)
      side.animate([{opacity:.4,transform:'translateX(12px)'},{opacity:1,transform:'none'}],{duration:210,easing:'cubic-bezier(.23,1,.32,1)'});
    if(refresh) { if(hadFocus) back.focus({preventScroll:true}); return; }
    side.scrollTop=0; back.focus({preventScroll:true}); side.scrollIntoView({block:'nearest'});
  }
  function taskRow(s,x,tone) {
    const row=make('div','sv-row '+tone), b=button('',e=>preview(s,x,b,e.detail),'sv-open');
    b.dataset.id=x.task; const plan=x.progress, time=x.closed_at || x.last_heartbeat_at || plan?.updated_at || x.created;
    b.append(make('strong','',x.title));
    const status=[x.who==='GONA'?'GONA':'',x.label,time?(x.closed_at?'Fin ':x.last_heartbeat_at?'Activité ':plan?.updated_at?'Plan ':'Créée ')+stamp(time):''].filter(Boolean);
    b.append(make('small','',status.join(' · ')));
    const next=x.state==='running' ? plan?.next || plan?.steps?.find(y=>!y.done)?.label : x.state==='waiting'?'':x.detail;
    if(next && next!==x.label) b.append(make('span','sv-next',next));
    if(plan?.steps?.length && x.state!=='done') b.append(TaskTracking.meter(plan,'sv:'+x.task));
    row.append(b);
    if(x.state==='waiting') row.append(button('À toi ↗',ouvrirAtoi));
    if(x.state==='done') row.append(button('Lire ↗',()=>openCard(x.task)));
    return row;
  }
  function draw(s) {
    const {root,flags,items,filters,reports}=s, q=fold(s.search.value).trim();
    const focus=document.activeElement?.dataset, previous=focus?.id, chip=focus?.chip;
    const unread=x=>x.hasAttribute('data-unread');
    const options=reports?{new:['Non lus','cyan'],media:['Avec fichier','lime']} : groups;
    const matches=(x,k)=>reports?(k==='new'?unread(x):!!x.querySelector('.report-media,.sv-docs')):x.state===k;
    filters.replaceChildren();
    for(const [k,[label,tone]] of Object.entries(options)) {
      const n=items.filter(x=>matches(x,k)).length;
      if(!n && !flags.has(k) && !reports) continue;
      const b=button(label+' · '+n,()=>{if(flags.has(k)) flags.delete(k); else flags.add(k);draw(s);},tone);
      b.dataset.chip=k; b.setAttribute('aria-pressed',String(flags.has(k))); filters.append(b);
    }
    let count=0;
    if(reports) {
      for(const x of items) {
        x.hidden=!fold(x.textContent).includes(q) || ![...flags].every(k=>matches(x,k));
        if(!x.hidden) count++;
      }
    } else {
      const frag=document.createDocumentFragment();
      const person=x=>x.who==='toi' || x.state==='waiting'?'À toi':x.who==='GONA' || ['running','queued','blocked','paused','unconfirmed'].includes(x.state)?'GONA':'Historique';
      const sections=s.byPerson ? {'À toi':['◆ À toi','ambre'],GONA:['▶ GONA','cyan'],Historique:['Historique','lime']} : groups;
      for(const [k,[label,tone]] of Object.entries(sections)) {
        const rows=items.filter(x=>(!flags.size || flags.has(x.state)) && (s.byPerson?person(x):x.state)===k && fold([x.title,x.detail,x.progress?.next,x.who,x.label].join(' ')).includes(q));
        if(!rows.length) continue;
        count+=rows.length; frag.append(make('h3','sv-group '+tone,label+' · '+rows.length));
        for(const x of rows) frag.append(taskRow(s,x,groups[x.state]?.[1] || tone));
      }
      root.replaceChildren(frag);
    }
    s.info.textContent=count+' / '+items.length;
    s.grid.querySelector('.sv-empty')?.remove();
    if(!count && items.length) root.after(button('Aucun résultat · Tout voir',()=>reset(s),'sv-empty'));
    const rows=[...root.querySelectorAll('.sv-open')];
    const selected=rows.find(b=>b.dataset.id===s.chosen && !b.closest('article[hidden]'));
    if(s.chosen && !selected) close(s); else selected?.setAttribute('aria-current','true');
    if(previous) rows.find(b=>b.dataset.id===previous)?.focus({preventScroll:true});
    if(chip) [...filters.children].find(b=>b.dataset.chip===chip)?.focus({preventScroll:true});
  }
  function palette(s) {
    const d=make('dialog','sv-palette'), q=make('input','sv-search'), list=make('div','sv-commands');
    q.placeholder='Action ou titre…'; q.setAttribute('aria-label','Rechercher une commande');
    const actions=[['Rechercher   /',()=>s.search.focus()],['Tout voir',()=>reset(s)],['Tâches',()=>openView('tasks',false)],['Comptes rendus',()=>openView('reports',false)],['À toi',ouvrirAtoi]];
    for(const b of s.side.querySelectorAll('.sv-tools button:not(:disabled)')) actions.push([b.textContent,()=>b.click()]);
    for(const b of s.root.querySelectorAll('.sv-open')) if(!b.closest('article[hidden]')) actions.push([b.dataset.name || b.firstChild.textContent,()=>b.click()]);
    q.oninput=()=>list.replaceChildren(...actions.filter(([label])=>fold(label).includes(fold(q.value))).map(([label,fn])=>button(label,()=>{d.close();fn();})));
    d.append(button('Fermer',()=>d.close()),make('h3','','Commandes'),q,make('p','','Ctrl ou ⌘ K · ↑ ↓ parcourir · Entrée ouvrir · Échap fermer'),list);
    d.onkeydown=e=>{
      if(e.key==='Enter' && e.target===q){e.preventDefault();list.firstChild?.click();}
      if(['ArrowDown','ArrowUp'].includes(e.key)) {e.preventDefault(); const a=[q,...list.children];a[Math.max(0,Math.min(a.length-1,a.indexOf(e.target)+(e.key==='ArrowDown'?1:-1)))].focus();}
    };
    q.oninput(); d.onclose=()=>d.remove(); document.body.append(d);d.showModal();q.focus();
  }
  function shortcuts(e) {
    const s=views.get(document.getElementById('app-view')?.dataset.view);
    if(!s || s.page.hidden || document.querySelector('dialog[open]') || e.isComposing || e.defaultPrevented) return;
    if((e.metaKey||e.ctrlKey) && e.key.toLowerCase()==='k') {e.preventDefault();palette(s);return;}
    if(e.target.closest('input,textarea,select,[contenteditable]') || e.altKey || e.ctrlKey || e.metaKey) return;
    if(e.key==='/'){e.preventDefault();s.search.focus();}
    if(e.key==='Escape') s.side.querySelector('button')?.click();
  }
  function tasks(root,items) {
    const s=views.get('tasks') || mount('tasks',root);
    const snap=TaskTracking.flipStart(root,'.sv-open',b=>b.dataset.id);
    const selected=s.chosen, changed=selected && JSON.stringify(s.items.find(x=>x.task===selected))!==JSON.stringify(items.find(x=>x.task===selected));
    s.items=items.map(x=>({...x,title:subject(x.title),result:plain(x.result)})); draw(s);
    if(changed && s.chosen) {
      const current=s.items.find(x=>x.task===selected);
      const row=[...root.querySelectorAll('.sv-open')].find(n=>n.dataset.id===selected);
      if(current && row) preview(s,current,row,false,true);
    }
    TaskTracking.flipEnd(root,snap);
  }
  function reports(root,data) {
    const s=views.get('reports') || mount('reports',root);close(s);
    s.items=[...root.querySelectorAll('article.report')];
    s.items.forEach((card,i)=>{
      const x=data[i], b=button('Aperçu',e=>preview(s,x,b,e.detail),'sv-open');
      b.dataset.id=x.task || x.key; b.dataset.name=subject(x.title || x.source || 'Compte rendu');card.querySelector('.report-head').append(b);
      if(!x.report){const docs=documents(x.text);if(docs) card.append(docs);}
    });
    draw(s);
    if(!s.watch) {
      s.watch=new MutationObserver(()=>draw(s));s.watch.observe(root,{subtree:true,attributes:true,attributeFilter:['data-unread']});
    }
  }
  if(typeof document!=='undefined') {settings();document.addEventListener('keydown',shortcuts);}
  return {management,tasks,reports,classic,documents,plain,subject,reveal(){const s=views.get('reports');if(s){close(s);reset(s);}}};
})();
