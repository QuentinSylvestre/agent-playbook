// The model stays immutable. Edits are review suggestions, independent of the
// source revision. The three projections share the same ELK coordinates.
;(() => {
  const root = document.getElementById('explorer'), model = QX.model;
  if (!root || !model?.views?.length) return;
  const { views, nodes, edges, tour = [], evidence = [] } = model;
  const entities = new Map([...nodes, ...edges].map(x => [x.id, x]));
  const excerpts = new Map(evidence.map(x => [x.id, x]));
  const ids = v => [...v.nodes, ...v.edges];
  const KINDS = { step: 'Code that runs', store: 'Data that waits', outside: 'Outside the system' };
  const hasChanges = v => ids(v).some(id => changed(entities.get(id)));
  const changed = x => x.status && x.status !== 'unchanged';
  const inView = id => ids(view).includes(id);
  const visible = x => !(mode === 'Before' && x.status === 'added' || mode === 'After' && x.status === 'removed');
  const emptyEdits = () => ({ positions: {}, corrections: {} });
  let edits = window.qxReadEdits?.() || emptyEdits();
  const past = [], future = [];
  let view = views[0], mode = 'Changes', selected = null, editing = false;
  let step = -1, timer = null, drag = null;
  const get = selector => root.querySelector(selector);
  const all = selector => root.querySelectorAll(selector);
  const own = (obj, key) => Object.prototype.hasOwnProperty.call(obj || {}, key) ? obj[key] : null;
  function correction(id) {
    const c = own(edits.corrections, id);
    return typeof c?.label === 'string' && typeof c.description === 'string' ? c : null;
  }
  function project(id) {
    const x = entities.get(id), c = correction(id);
    if (mode === 'Before') return { ...x, ...x.before };
    return c ? { ...x, label: c.label, description: c.description } : x;
  }
  function position(id) {
    const p = own(own(edits.positions, view.id), id);
    return Number.isFinite(p?.x) && Number.isFinite(p?.y) ? p : null;
  }
  const status = x => mode === 'Changes' && changed(x) ? x.status : 'unchanged';
  const symbol = x => ({ added: '+', removed: '−', changed: 'Δ' }[status(x)] || '');
  const name = id => project(id).label;
  const badge = x => symbol(x) ? '<span class="xe-badge">' + symbol(x) + ' ' + esc(x.status) + '</span>' : '';
  const destination = id => '<button type="button" class="xe-link" data-go="' + esc(id) + '">' + esc(name(id)) + '</button>';
  const annotation = (kind, id) => window.qxComment ? '<button type="button" data-note="' + kind + '" data-key="' + esc(id) + '">Comment</button>' : '';

  root.innerHTML = `
    <div class="xe-tools">
      <div class="xe-steps" role="group" aria-label="Diagram"></div>
      <div class="xe-modes" role="group" aria-label="Revision">
        <button>Before</button><button>After</button><button>Changes</button>
      </div>
      <button class="xe-index-btn">Index</button>
      <button class="xe-edit">Edit</button>
      <button class="xe-expand">Full screen</button>
    </div>
    <div class="xe-revisions" hidden>
      <span>Drag a component to move it in this diagram. Select an item to suggest a correction.</span>
      <button>Undo</button><button>Redo</button><button>Reset</button>
    </div>
    <div class="xe-grid">
      <div class="xe-index" aria-label="Diagram index">
        <input type="search" aria-label="Filter index" placeholder="Find in diagram">
        <div class="xe-items"></div>
      </div>
      <div class="xe-stage">
        <svg role="group" aria-label="Interactive diagram"><defs></defs><g class="xe-world"></g></svg>
        <div class="xe-zoom">
          <button aria-label="Zoom out">−</button><button>Fit</button><button aria-label="Zoom in">+</button>
          <label><input type="checkbox" checked> Follow</label>
        </div>
        <div class="xe-kinds"></div>
        <div class="xe-legend"><span data-status="added">+ Added</span>
          <span data-status="removed">− Removed</span><span data-status="changed">Δ Changed</span></div>
      </div>
      <div class="xe-split" role="separator" aria-orientation="vertical" aria-label="Width of the code panel" tabindex="0" title="Drag to resize, double-click to reset"></div>
      <div class="xe-info" aria-label="Inspector"></div>
    </div>
    <div class="xe-tour">
      <div class="xe-controls"><button>Previous</button><button>Next</button><button>Play</button></div>
      <div class="xe-story" aria-live="polite"></div>
    </div>`;
  const steps = get('.xe-steps'), stage = get('.xe-stage'), svg = get('svg'), world = get('.xe-world');
  const info = get('.xe-info'), search = get('.xe-index input'), story = get('.xe-story');
  const [prev, next, play] = all('.xe-controls button');
  const [undo, redo, reset] = all('.xe-revisions button');
  const [minus, fitButton, plus] = all('.xe-zoom button');
  // The main flow is a row of numbered steps. A side branch has no number, since it is not on the way.
  const main = views.filter(v => !v.side), side = views.filter(v => v.side);
  const heading = v => v.side ? v.title : (main.length > 1 ? main.indexOf(v) + 1 + '. ' : '') + v.title;
  const tab = v => '<button type="button" data-step="' + esc(v.id) + '">' + esc(heading(v)) + '</button>';
  steps.innerHTML = main.map(tab).join('') + (side.length ? '<span>Side branch</span>' + side.map(tab).join('') : '');

  // Coordinates are in ELK units. Hiding an item never triggers another layout.
  let scale = 1, tx = 0, ty = 0, fitting = true;
  function camera() {
    world.setAttribute('transform', `translate(${tx},${ty}) scale(${scale})`);
  }
  function fit() {
    fitting = true;
    if (!stage.clientWidth) return;
    const above = hasChanges(view) ? 40 : 8;
    let left = 0, top = 0, right = view.layout.width, bottom = view.layout.height;
    for (const n of view.layout.children) {
      const p = position(n.id) || n;
      left = Math.min(left, p.x); right = Math.max(right, p.x + n.width);
      top = Math.min(top, p.y); bottom = Math.max(bottom, p.y + n.height);
    }
    scale = Math.min(1.4, (stage.clientWidth - 26) / (right - left || 1), (stage.clientHeight - above - 54) / (bottom - top || 1));
    tx = (stage.clientWidth - (right + left) * scale) / 2;
    ty = above + (stage.clientHeight - above - 54 - (bottom + top) * scale) / 2;
    camera();
  }
  function zoom(factor, x = stage.clientWidth / 2, y = stage.clientHeight / 2) {
    const k = Math.max(.04, Math.min(6, scale * factor)) / scale;
    fitting = false; tx = x - k * (x - tx); ty = y - k * (y - ty); scale *= k; camera();
  }
  function follow() {
    if (!selected || !get('.xe-zoom input').checked || !stage.clientWidth) return;
    const g = shapes.get(selected);
    if (!g) return;
    const b = g.getBBox(), width = stage.clientWidth, height = stage.clientHeight;
    if (b.x * scale + tx >= 4 && (b.x + b.width) * scale + tx < width &&
        b.y * scale + ty >= 32 && (b.y + b.height) * scale + ty < height - 48 && scale >= .6) return;
    fitting = false;
    scale = Math.min(Math.max(1, scale), (width - 32) / (b.width || 1), (height - 100) / (b.height || 1));
    tx = width / 2 - (b.x + b.width / 2) * scale;
    ty = height / 2 - (b.y + b.height / 2) * scale;
    camera();
  }
  minus.onclick = () => zoom(.8);
  plus.onclick = () => zoom(1.25);
  fitButton.onclick = fit;
  svg.addEventListener('wheel', e => {
    if (!e.ctrlKey && !root.classList.contains('xe-full')) return;
    pause();
    e.preventDefault();
    const r = svg.getBoundingClientRect();
    zoom(e.deltaY < 0 ? 1.12 : 1 / 1.12, e.clientX - r.left, e.clientY - r.top);
  }, { passive: false });

  const shapes = new Map();
  let highlighted;
  function highlight(id) {
    if (highlighted === id) return;
    highlighted = id;
    const related = new Set([id]);
    for (const edgeId of view.edges) {
      const e = project(edgeId);
      if (!visible(e) || ![edgeId, e.source, e.target].includes(id)) continue;
      [edgeId, e.source, e.target].forEach(k => related.add(k));
    }
    shapes.forEach((g, key) => {
      g.classList.toggle('xe-hot', id === key);
      g.classList.toggle('xe-dim', !!id && !related.has(key));
    });
  }
  // Keep full labels in the index and inspector. Wrap long titles inside
  // fixed boxes so a rename cannot move another component.
  const measure = document.createElement('canvas').getContext('2d');
  function caption(title, x, y, width, size, most = 2) {
    measure.font = '500 ' + size + 'px "Source Sans 3", "Source Sans Pro", system-ui, sans-serif';
    const lines = [''];
    for (const ch of title) {
      const i = lines.length - 1;
      if (measure.measureText(lines[i] + ch).width <= width) lines[i] += ch;
      else if (i < most - 1) {
        const at = lines[0].lastIndexOf(' ');
        lines.push((at > 0 ? lines[0].slice(at + 1) : '') + ch);
        if (at > 0) lines[0] = lines[0].slice(0, at);
      } else {
        lines[i] = Array.from(lines[i]).slice(0, -2).join('') + '…'; break;
      }
    }
    return lines.map((s, i) => `<text x="${x}" y="${y + (i - (lines.length - 1) / 2) * (size + 2)}" font-size="${size}">${esc(s)}</text>`).join('');
  }
  const tones = ['unchanged', 'changed', 'added', 'removed'];
  get('defs').innerHTML = tones.map(s => `<marker id="xe-${s}" data-status="${s}" markerWidth="9" markerHeight="9" refX="8" refY="4" orient="auto" markerUnits="userSpaceOnUse"><path d="M0,0 L8,4 L0,8Z"/></marker>`).join('');
  // Data that waits is a cylinder, code that runs a box, and what is outside the system a rounded box.
  function outline(kind, x, y, w, h) {
    if (kind !== 'store') return `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${kind === 'outside' ? h / 2 : 6}"/>`;
    const r = 8, a = `${w / 2},${r}`;
    return `<rect class="xe-area" x="${x}" y="${y}" width="${w}" height="${h}"/>
      <path class="xe-shape" d="M${x},${y + r} v${h - 2 * r} a${a} 0 0 0 ${w},0 v${2 * r - h} a${a} 0 0 0 ${-w},0 a${a} 0 0 0 ${w},0"/>`;
  }
  function band(b, named) {
    if (!b.nodes.some(id => visible(entities.get(id)))) return '';
    let x = b.x, y = b.y, right = b.x + b.width, bottom = b.y + b.height;
    for (const n of view.layout.children) {
      const p = b.nodes.includes(n.id) && position(n.id);
      if (!p) continue;
      x = Math.min(x, p.x - 16); right = Math.max(right, p.x + n.width + 16);
      y = Math.min(y, p.y - 32); bottom = Math.max(bottom, p.y + n.height + 14);
    }
    return named ? `<g class="xe-place"><text x="${x + 16}" y="${y + 17}" font-size="14">${esc(b.where)}</text></g>`
      : `<g class="xe-band"><rect x="${x}" y="${y}" width="${right - x}" height="${bottom - y}" rx="10"/></g>`;
  }
  // A box shared with another diagram names it and opens it.
  const way = l => ({ from: 'comes from ', to: 'goes to ', both: 'part of ' })[l.how] + heading(views.find(v => v.id === l.view));
  function item(x, kind, body) {
    const label = esc(x.label), state = status(x);
    return `<g class="xe-${kind}" data-entity="${esc(x.id)}" data-status="${state}" role="button" tabindex="0" aria-label="${label}">
      <title>${label}</title>${body}</g>`;
  }
  function nodeShape(n) {
    const x = project(n.id);
    if (!visible(x)) return '';
    const p = position(n.id) || n, links = view.layout.links[n.id] || [], tall = n.height - 16 * links.length;
    const cx = p.x + n.width / 2, cy = p.y + tall / 2;
    const tag = [symbol(x) && symbol(x) + ' ' + x.status, x.inferred && 'inferred'].filter(Boolean).join(' · ');
    return item(x, 'node', `${outline(x.kind, p.x, p.y, n.width, n.height)}
      ${caption(x.label, cx, cy - (tag ? 8 : 0) - (x.caption ? 8 : 0) + (x.kind === 'store' ? 5 : 0), n.width - 20, 14, x.caption && tag ? 1 : 2)}
      ${x.caption ? `<g class="xe-caption">${caption(x.caption, cx, cy + (tag ? 4 : 12) + (x.kind === 'store' ? 3 : 0), n.width - 16, 13, 1)}</g>` : ''}
      ${tag ? `<text class="xe-tag" x="${cx}" y="${p.y + tall - 10}" font-size="11">${esc(tag)}</text>` : ''}`) + links.map((l, i) =>
      `<g class="xe-away" data-near="${esc(n.id)}" data-home="${esc(l.view)}" role="button" tabindex="0" aria-label="${esc(x.label + ', ' + way(l))}">
        ${caption(way(l), cx, p.y + tall + 16 * i + (x.kind === 'store' ? 0 : 3), n.width - 12, 13, 1)}</g>`).join('');
  }
  function offset(id) {
    const p = position(id), n = view.layout.children.find(c => c.id === id);
    return p && n ? { x: p.x - n.x, y: p.y - n.y } : { x: 0, y: 0 };
  }
  function edgeShape(e) {
    const x = project(e.id);
    if (!visible(x)) return '';
    const a = offset(x.source), b = offset(x.target);
    const routes = e.sections.map(s => {
      const points = [s.startPoint, ...(s.bendPoints || []), s.endPoint];
      // Interpolate moved endpoints through the original bends. Self-loops
      // translate rigidly and undo restores the exact original route.
      return points.map((p, i) => {
        const t = i / (points.length - 1);
        return `${i ? 'L' : 'M'}${p.x + a.x * (1 - t) + b.x * t},${p.y + a.y * (1 - t) + b.y * t}`;
      }).join(' ');
    }).join(' ');
    const l = e.labels?.[0], s = e.sections[0];
    const w = l?.width || 120, h = l?.height || 34;
    const cx = (l ? l.x + w / 2 : (s.startPoint.x + s.endPoint.x) / 2) + (a.x + b.x) / 2;
    const cy = (l ? l.y + h / 2 : (s.startPoint.y + s.endPoint.y) / 2) + (a.y + b.y) / 2;
    const title = [symbol(x), x.label, x.inferred && '?'].filter(Boolean).join(' ');
    return item(x, 'edge', `<path class="xe-hit" d="${routes}"/><path class="xe-route" d="${routes}" marker-end="url(#xe-${status(x)})"/>
      <rect x="${cx - w / 2}" y="${cy - h / 2}" width="${w}" height="${h}"/>
      ${caption(title, cx, cy, w, 13)}`);
  }
  function draw() {
    const { bands, edges, children } = view.layout;
    world.innerHTML = bands.map(b => band(b)).join('') + edges.map(edgeShape).join('') +
      bands.map(b => band(b, true)).join('') + children.map(nodeShape).join('');
    shapes.clear(); highlighted = undefined;
    world.querySelectorAll('[data-entity]').forEach(g => shapes.set(g.dataset.entity, g));
    highlight(selected);
  }

  function index() {
    const needle = search.value.toLowerCase();
    function group(title, keys) {
      const rows = keys.map(project).filter(x => visible(x)).map(x => {
        const path = x.source ? name(x.source) + ' → ' + name(x.target) : [x.where, x.caption].filter(Boolean).join(' · ');
        if (!(x.label + ' ' + path).toLowerCase().includes(needle)) return '';
        return `<button data-go="${esc(x.id)}" data-status="${status(x)}" aria-pressed="${x.id === selected}">
          ${esc(x.label)} ${badge(x)}${path ? '<small>' + esc(path) + '</small>' : ''}</button>`;
      }).join('');
      return rows ? '<h3>' + title + '</h3>' + rows : '';
    }
    get('.xe-items').innerHTML = group('Components', view.nodes) + group('Connections', view.edges) || 'No matches';
  }
  function source(id, open) {
    const e = excerpts.get(id);
    const numbers = Array.from({ length: e.end - e.start + 1 }, (_, i) => i + e.start).join('\n');
    return `<details data-evidence="${esc(id)}" ${open ? 'open' : ''}>
      <summary>${esc(e.repo)}/${esc(e.path)} · L${e.start}–${e.end}</summary>
      <small>${esc(e.rev)}</small><pre><span>${numbers}</span><code>${esc(e.text)}</code></pre>
      ${window.qxHasDiff?.(e) ? '<button data-diff="' + esc(id) + '">See diff</button>' : ''}
      ${annotation('evidence', id)}</details>`;
  }
  function inspect() {
    root.classList.toggle('xe-selected', !!selected);
    if (selected && !visible(entities.get(selected))) {
      info.innerHTML = '<h3>' + esc(name(selected)) + '</h3><p>Absent in the ' + mode + ' view.</p>';
      return;
    }
    if (!selected) {
      info.innerHTML = '<h3>Explore the diagram</h3><p>Select a component or connection for its role, neighbors and supporting code.</p><p>Drag the canvas to pan. Use + and − to zoom. Follow keeps the selection in view.</p>';
      return;
    }
    const x = project(selected), original = entities.get(selected), proposed = mode !== 'Before' && correction(selected);
    const related = view.edges.map(project).filter(e => visible(e) && (e.source === selected || e.target === selected));
    const connections = related.map(e => {
      const incoming = e.target === selected;
      return `<li>${destination(e.id)} ${incoming ? 'from' : 'to'} ${destination(incoming ? e.source : e.target)}</li>`;
    }).join('');
    const siblings = views.filter(v => v !== view && ids(v).includes(selected));
    const before = mode === 'Changes' && x.before ? { ...original, ...x.before } : null;
    const fields = editing && mode !== 'Before';
    info.innerHTML = `
      <button class="xe-close" aria-label="Close inspector">×</button>
      <small data-status="${status(x)}">${x.source ? 'Connection' : KINDS[x.kind]}${x.where ? ' in ' + esc(x.where) : ''} ${badge(x)} ${x.inferred ? ' · Inferred' : ''}</small>
      <h3>${esc(x.label)}</h3>${x.caption ? '<p class="xe-what">' + esc(x.caption) + '</p>' : ''}
      ${x.source ? destination(x.source) + ' → ' + destination(x.target) : ''}
      <p>${proposed ? '<b>Suggested correction</b> · ' : ''}${esc(x.description)}</p>
      ${proposed ? '<p>Original · ' + esc(original.label) + ' — ' + esc(original.description) + '</p>' : ''}
      ${before ? '<p><b>Before' + (before.inferred ? ' · Inferred' : '') + '</b> · ' + esc(before.label) + ' — ' + esc(before.description) + '</p>' : ''}
      ${annotation('entity', selected)}
      ${fields ? `<div class="xe-form">
        <label>Label<input value="${esc(x.label)}"></label>
        <label>Description<textarea rows="4">${esc(x.description)}</textarea></label>
        <button class="xe-apply">Apply suggestion</button>
        <small>Applies across views. Source files stay unchanged.</small></div>` : ''}
      ${connections ? '<ul>' + connections + '</ul>' : ''}
      ${siblings.length ? '<p>Also in ' + siblings.map(v => '<button class="xe-link" data-view="' + esc(v.id) + '">' + esc(heading(v)) + '</button>').join(', ') + '</p>' : ''}
      ${(x.evidence || []).map((id, i) => source(id, i === 0)).join('')}
      ${(before?.evidence || []).filter(id => !x.evidence?.includes(id)).map(id => '<small>Before</small>' + source(id, false)).join('')}`;
    info.scrollTop = 0;
    fitCode();
    get('.xe-close').onclick = () => pick(null);
    if (fields) get('.xe-apply').onclick = () => {
      const label = get('.xe-form input').value.trim(), description = get('.xe-form textarea').value.trim();
      if (!label || !description) return;
      const corrections = { ...edits.corrections, [selected]: { label, description } };
      if (label === original.label && description === original.description) delete corrections[selected];
      save({ ...edits, corrections });
    };
  }
  function render() {
    all('.xe-steps button').forEach(b => b.setAttribute('aria-pressed', b.dataset.step === view.id));
    const kinds = [...new Set(view.nodes.map(id => entities.get(id).kind))];
    get('.xe-kinds').innerHTML = Object.keys(KINDS).filter(k => kinds.includes(k)).map(k => '<span><svg viewBox="0 0 26 18" aria-hidden="true"><g class="xe-node">' +
      (k === 'store' ? '<path class="xe-shape" d="M2,4 v10 a11,3 0 0 0 22,0 v-10 a11,3 0 0 0 -22,0 a11,3 0 0 0 22,0"/>' : outline(k, 2, 2, 22, 14)) + '</g></svg>' + KINDS[k] + '</span>').join('');
    const compare = hasChanges(view);
    get('.xe-modes').hidden = !compare;
    get('.xe-legend').hidden = !compare || mode !== 'Changes';
    all('.xe-modes button').forEach(b => b.setAttribute('aria-pressed', b.textContent === mode));
    get('.xe-edit').setAttribute('aria-pressed', editing);
    get('.xe-revisions').hidden = !editing;
    root.classList.toggle('xe-editing', editing);
    undo.disabled = !past.length; redo.disabled = !future.length;
    reset.disabled = !Object.keys(edits.corrections || {}).length && !Object.keys(edits.positions || {}).length;
    draw(); index(); inspect();
  }
  function choose(v, id) {
    const switching = v !== view;
    if (switching) { view = v; search.value = ''; }
    if (!hasChanges(view) || id && !visible(entities.get(id))) mode = 'Changes';
    selected = id;
    if (id && !wide.matches) setIndex(false);
    render();
    if (switching) fit();
    follow();
  }
  function leave(box) {
    pause();
    choose(views.find(v => v.id === box.dataset.home), box.dataset.near);
  }
  function pick(id) {
    pause();
    choose(!id || inView(id) ? view : views.find(v => ids(v).includes(id)), id);
  }
  search.oninput = index;
  all('.xe-modes button').forEach(b => b.onclick = () => {
    pause(); mode = b.textContent;
    render();
  });

  function save(value, remember = true) {
    if (window.qxWriteEdits?.(value) === false) { render(); return false; }
    if (remember) { past.push(edits); future.length = 0; }
    edits = value; render();
    return true;
  }
  function travel(from, to) {
    const old = edits;
    if (!from.length || !save(from[from.length - 1], false)) return;
    to.push(old); from.pop(); render();
  }
  undo.onclick = () => travel(past, future);
  redo.onclick = () => travel(future, past);
  window.qxReloadEdits = () => {
    past.length = future.length = 0;
    edits = window.qxReadEdits?.() || emptyEdits();
    render(); fit();
  };
  reset.onclick = () => { save(emptyEdits()); fit(); };
  get('.xe-edit').onclick = () => {
    pause(); editing = !editing;
    if (editing && mode === 'Before') mode = 'Changes';
    render();
  };

  // A tour advances only on request. Investigating a link, inspecting a
  // component, leaving the tab, or moving the camera pauses playback.
  function pause() {
    clearTimeout(timer); timer = null;
    play.textContent = step >= 0 && step < tour.length - 1 ? 'Resume' : 'Play';
  }
  function visit(i) {
    pause(); step = i;
    const t = tour[i];
    choose(views.find(v => v.id === t.view), t.target);
    prev.disabled = i === 0;
    next.textContent = i === tour.length - 1 ? 'Restart' : 'Next';
    story.innerHTML = `<strong>${i + 1} / ${tour.length} · ${esc(t.title)}</strong> ${annotation('tour', t.id)}<div></div>`;
    const prose = story.querySelector('div');
    let start = 0;
    for (const m of t.text.matchAll(/\[\[([^|]+)\|([^\]]+)\]\]/g)) {
      if (!entities.has(m[1])) continue;
      const b = document.createElement('button');
      b.dataset.go = m[1]; b.className = 'xe-link'; b.textContent = m[2];
      prose.append(t.text.slice(start, m.index), b); start = m.index + m[0].length;
    }
    prose.append(t.text.slice(start));
    pause();
  }
  function advance(resume = false) {
    visit(resume ? step : (step + 1) % tour.length);
    if (step === tour.length - 1) return;
    play.textContent = 'Pause';
    timer = setTimeout(advance, Math.max(5500, tour[step].text.length * 65));
  }
  get('.xe-tour').hidden = !tour.length;
  prev.disabled = true; prev.onclick = () => visit(step - 1);
  next.textContent = 'Start tour'; next.onclick = () => visit((step + 1) % tour.length);
  play.hidden = tour.length < 2;
  play.onclick = () => timer ? pause() : advance(step >= 0 && step < tour.length - 1);
  if (tour.length) story.textContent = tour[0].title;
  document.addEventListener('visibilitychange', () => { if (document.hidden) pause(); });
  root.addEventListener('pointerdown', e => { if (e.target !== play) pause(); });
  root.addEventListener('click', e => {
    const b = e.target.closest('button');
    if (!b) return;
    const d = b.dataset;
    if (d.step) { pause(); choose(views.find(v => v.id === d.step), null); }
    if (d.go) pick(d.go);
    if (d.view) choose(views.find(v => v.id === d.view), selected);
    if (d.note) window.qxComment?.(d.note, d.key, b);
    if (d.diff) {
      const pre = b.closest('details').querySelector('pre');
      const place = { view: view.id, id: selected, code: d.diff, full: root.classList.contains('xe-full'), top: info.scrollTop, x: pre.scrollLeft, y: pre.scrollTop };
      full(false); window.qxDiff?.(excerpts.get(d.diff), place, selected && name(selected));
    }
  });
  // Back from the diff: the same step, the same box, and the code where the reader left it.
  window.qxReturn = p => {
    const v = views.find(v => v.id === p.view);
    if (!v) return;
    if (v !== view || selected !== p.id) choose(v, ids(v).includes(p.id) ? p.id : null);
    if (p.full) full(true);
    const button = [...info.querySelectorAll('[data-diff]')].find(b => b.dataset.diff === p.code);
    if (!button) return;
    const box = button.closest('details'), pre = box.querySelector('pre');
    box.open = true; fitCode();
    info.scrollTop = +p.top || 0; pre.scrollTop = +p.y || 0; pre.scrollLeft = +p.x || 0;
    // Afterwards, because the browser drops the focus when it returns to an address that names an element of the page.
    requestAnimationFrame(() => button.focus({ preventScroll: true }));
    button.classList.add('back-flash'); setTimeout(() => button.classList.remove('back-flash'), 1700);
  };
  window.qxReveal = (kind, id) => {
    pause();
    if (kind === 'tour') {
      const i = tour.findIndex(t => t.id === id);
      if (i < 0) return null;
      visit(i);
    } else if (kind === 'evidence') {
      const x = [...entities.values()].find(x => x.evidence?.includes(id) || x.before?.evidence?.includes(id));
      if (!x) return null;
      mode = 'Changes'; pick(x.id);
      for (const box of all('details')) if (box.dataset.evidence === id) box.open = true;
    } else if (kind === 'entity' && entities.has(id)) pick(id);
    else return null;
    return [...all('[data-note]')].find(b => b.dataset.note === kind && b.dataset.key === id) || null;
  };

  // Capture on the stable SVG, never an element replaced during a redraw.
  svg.onpointerdown = e => {
    if (e.button !== 0 || drag) return;
    const id = e.target.closest('[data-entity]')?.dataset.entity, near = e.target.closest('[data-near]');
    const node = editing && view.layout.children.find(n => n.id === id);
    drag = { pointer: e.pointerId, id, near, x: e.clientX, y: e.clientY, tx, ty, edits,
      start: node && (position(id) || node) };
    svg.setPointerCapture(e.pointerId);
  };
  svg.onpointermove = e => {
    if (drag?.pointer !== e.pointerId) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) < 4) return;
    drag.moved = true;
    fitting = false;
    if (drag.start) {
      const point = { x: drag.start.x + dx / scale, y: drag.start.y + dy / scale };
      const points = { ...own(edits.positions, view.id), [drag.id]: point };
      edits = { ...edits, positions: { ...edits.positions, [view.id]: points } };
      draw();
    } else { tx = drag.tx + dx; ty = drag.ty + dy; camera(); }
  };
  svg.onpointerup = e => {
    if (drag?.pointer !== e.pointerId) return;
    const d = drag; drag = null;
    if (!d.moved && d.near) leave(d.near);
    else if (!d.moved) pick(d.id || null);
    else if (d.start) {
      const moved = edits; edits = d.edits; selected = d.id; save(moved);
    }
  };
  svg.onlostpointercapture = () => {
    if (drag) { edits = drag.edits; drag = null; draw(); }
  };
  svg.onkeydown = e => {
    const id = e.target.closest('[data-entity]')?.dataset.entity, near = e.target.closest('[data-near]');
    if (!id && !near || !['Enter', ' '].includes(e.key)) return;
    if (near) { e.preventDefault(); const to = near.dataset.near; leave(near); shapes.get(to)?.focus(); return; }
    e.preventDefault(); pick(id); shapes.get(id)?.focus();
  };
  function hover(e) {
    if (drag || e.pointerType === 'touch') return;
    const el = e.target.closest('[data-go],[data-entity]');
    if (el) highlight(el.dataset.go || el.dataset.entity);
  }
  root.addEventListener('pointermove', hover);
  root.addEventListener('focusin', hover);
  root.addEventListener('pointerout', () => { if (!drag) highlight(selected); });
  root.addEventListener('focusout', () => highlight(selected));
  // The reader sets the width of the panel. The styles keep room for the diagram.
  const split = get('.xe-split'), WIDTH = 'xe-panel';
  function panel(width) {
    if (width) root.style.setProperty('--xe-panel', Math.max(240, Math.round(width)) + 'px');
    else root.style.removeProperty('--xe-panel');
    const real = Math.round(info.getBoundingClientRect().width);
    if (width && real) root.style.setProperty('--xe-panel', real + 'px');
    split.setAttribute('aria-valuenow', real);
    try { width ? localStorage.setItem(WIDTH, real || width) : localStorage.removeItem(WIDTH); } catch (e) {}
  }
  try { const saved = parseInt(localStorage.getItem(WIDTH), 10); if (saved) root.style.setProperty('--xe-panel', saved + 'px'); } catch (e) {}
  split.onpointerdown = e => {
    if (e.button !== 0) return;
    const from = e.clientX, width = info.getBoundingClientRect().width;
    e.preventDefault(); split.setPointerCapture(e.pointerId);
    split.onpointermove = m => panel(width + from - m.clientX);
    split.onpointerup = split.onpointercancel = () => { split.onpointermove = null; };
  };
  split.ondblclick = () => panel(0);
  split.onkeydown = e => {
    const step = { ArrowLeft: 40, ArrowRight: -40 }[e.key];
    if (!step && e.key !== 'Home') return;
    e.preventDefault(); panel(step ? info.getBoundingClientRect().width + step : 0);
  };
  // A code block ends inside the panel, so its sideways scrollbar is always in reach.
  function fitCode() {
    const height = info.clientHeight;
    if (!height) return;
    let first = true;
    info.querySelectorAll('details[open] pre').forEach(pre => {
      const above = pre.getBoundingClientRect().top - info.getBoundingClientRect().top + info.scrollTop;
      const room = height - above - 14;
      pre.style.maxHeight = (first && room >= 200 ? room : Math.max(160, height - 60)) + 'px';
      first = false;
    });
  }
  info.addEventListener('toggle', fitCode, true);
  new ResizeObserver(fitCode).observe(info);
  const wide = window.matchMedia('(min-width: 1100px)');
  function setIndex(on) {
    root.classList.toggle('xe-show-index', on);
    get('.xe-index-btn').setAttribute('aria-pressed', on);
  }
  setIndex(wide.matches);
  wide.addEventListener('change', () => setIndex(wide.matches));
  get('.xe-index-btn').onclick = () => setIndex(!root.classList.contains('xe-show-index'));
  function full(on) {
    root.classList.toggle('xe-full', on);
    get('.xe-expand').textContent = on ? 'Exit full screen' : 'Full screen';
    get('.xe-expand').setAttribute('aria-pressed', on);
    if (on && wide.matches) setIndex(true);
  }
  get('.xe-expand').onclick = () => full(!root.classList.contains('xe-full'));
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && !document.querySelector('.cm-card') && root.classList.contains('xe-full')) full(false);
  });
  new ResizeObserver(() => {
    if (!stage.clientWidth) { pause(); full(false); }
    else { if (fitting) fit(); follow(); }
  }).observe(stage);
  render(); fit();
})();
