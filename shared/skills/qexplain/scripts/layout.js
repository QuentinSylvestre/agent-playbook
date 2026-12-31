// Compute one union layout per view. Only coordinates travel to the reader.
const path = require('node:path');
if (process.env.QEXPLAIN_ELK && !path.isAbsolute(process.env.QEXPLAIN_ELK)) throw Error("QEXPLAIN_ELK must be an absolute file path");
const ELK = require(process.env.QEXPLAIN_ELK || path.join(__dirname, '..', 'node_modules', 'elkjs', 'lib', 'elk.bundled.js'));
const elk = new ELK();
// The part of the tab a diagram gets on a laptop. Without a direction, the one that is drawn larger here wins.
const STAGE = { width: 800, height: 560 };
const OPTIONS = {
  'elk.algorithm': 'layered', 'elk.edgeRouting': 'ORTHOGONAL', 'elk.hierarchyHandling': 'INCLUDE_CHILDREN',
  'elk.json.shapeCoords': 'ROOT', 'elk.json.edgeCoords': 'ROOT',
  'elk.spacing.nodeNode': '36', 'elk.layered.spacing.nodeNodeBetweenLayers': '16', 'elk.layered.spacing.edgeNodeBetweenLayers': '12',
  'elk.spacing.edgeNode': '24', 'elk.padding': '[top=8,left=8,bottom=8,right=8]'
};

// One band per place. A flow that leaves a place and comes back gets a second band for it,
// or the diagram would have to fold back on itself.
function bands(view, byNode, byEdge) {
  const into = new Map(view.nodes.map(id => [id, []]));
  for (const id of view.edges) into.get(byEdge.get(id).target).push(byEdge.get(id).source);
  const visits = new Map(), open = new Set();
  function visit(id) {
    if (visits.has(id)) return visits.get(id);
    open.add(id);
    let n = 0;
    for (const from of into.get(id)) if (!open.has(from)) n = Math.max(n, visit(from) + (byNode.get(from).where === byNode.get(id).where ? 0 : 1));
    open.delete(id); visits.set(id, n);
    return n;
  }
  const result = new Map();
  for (const id of view.nodes) {
    const where = byNode.get(id).where, key = where + '\n' + visit(id);
    if (!result.has(key)) result.set(key, {where, nodes: []});
    result.get(key).nodes.push(id);
  }
  return [...result.values()];
}

async function layout({nodes, edges, views}) {
  const byNode = new Map(nodes.map(n => [n.id, n])), byEdge = new Map(edges.map(e => [e.id, e]));
  const result = [];
  for (const view of views) {
    // A box that another view shows too says so when the flow comes from there or goes there.
    // Every connection belongs to a view, so the way on is always in a view that shares a box with this one.
    const links = new Map();
    for (const e of edges) {
      if (view.edges.includes(e.id) || view.nodes.includes(e.source) === view.nodes.includes(e.target)) continue;
      const [here, how] = view.nodes.includes(e.source) ? [e.source, 'to'] : [e.target, 'from'];
      const home = views.filter(v => v.edges.includes(e.id)).sort((a, b) => !!a.side - !!b.side)[0].id;
      if (!links.has(here)) links.set(here, new Map());
      const known = links.get(here).get(home);
      links.get(here).set(home, known && known !== how ? 'both' : how);
    }
    const box = id => ({id, width: 240, height: 64 + 16 * (links.get(id)?.size || 0)});
    const placed = byNode.get(view.nodes[0]).where ? bands(view, byNode, byEdge) : null;
    const graph = direction => ({
      id: '$root', layoutOptions: {...OPTIONS, 'elk.direction': direction},
      children: (placed ? placed.map((b, i) => ({id: 'band:' + i, children: b.nodes.map(box),
          layoutOptions: {'elk.padding': '[top=32,left=16,bottom=14,right=16]'}})) : view.nodes.map(box)),
      edges: view.edges.map(id => byEdge.get(id)).map(e => {
        const size = Math.max(e.label.length, e.before?.label?.length || 0);
        return {id: e.id, sources: [e.source], targets: [e.target],
          labels: [{text: e.label, width: Math.min(156, size * 7 + 12), height: size * 7 > 144 ? 34 : 18}]};
      })
    });
    const tried = await Promise.all((view.direction ? [view.direction] : ['RIGHT', 'DOWN']).map(d => elk.layout(graph(d))));
    const scale = g => Math.min(1, STAGE.width / g.width, STAGE.height / g.height);
    const best = tried.reduce((a, b) => scale(b) > scale(a) ? b : a);
    const place = ({id, x, y, width, height}) => ({id, x, y, width, height});
    result.push({
      width: best.width, height: best.height,
      children: best.children.flatMap(c => c.children || [c]).map(place), edges: best.edges,
      bands: best.children.filter(c => c.children).map((c, i) => ({...place(c), where: placed[i].where, nodes: placed[i].nodes})),
      links: Object.fromEntries([...links].map(([id, to]) => [id, [...to].map(([view, how]) => ({view, how}))]))
    });
  }
  process.stdout.write(JSON.stringify(result));
}
layout(JSON.parse(require('node:fs').readFileSync(0, 'utf8'))).catch(err => {
  console.error(err.message);
  process.exitCode = 1;
});
