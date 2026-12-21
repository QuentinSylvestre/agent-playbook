// Compute one union layout per view. Only coordinates travel to the reader.
const path = require('node:path');
if (process.env.QEXPLAIN_ELK && !path.isAbsolute(process.env.QEXPLAIN_ELK)) throw Error("QEXPLAIN_ELK must be an absolute file path");
const ELK = require(process.env.QEXPLAIN_ELK || path.join(__dirname, '..', 'node_modules', 'elkjs', 'lib', 'elk.bundled.js'));
const elk = new ELK();
async function layout({nodes, edges, views}) {
  const byId = new Map(edges.map(e => [e.id, e]));
  const result = [];
  for (const view of views) {
    const graph = await elk.layout({
      id: '$root',
      layoutOptions: {
        'elk.algorithm': 'layered', 'elk.direction': view.direction,
        'elk.edgeRouting': 'ORTHOGONAL', 'elk.spacing.nodeNode': '42',
        'elk.layered.spacing.nodeNodeBetweenLayers': '64',
        'elk.spacing.edgeNode': '24', 'elk.padding': '[top=28,left=28,bottom=28,right=28]'
      },
      children: view.nodes.map(id => ({id, width: 200, height: 80})),
      edges: view.edges.map(id => {
        const e = byId.get(id);
        const size = Math.max(e.label.length, e.before?.label?.length || 0);
        return {id, sources: [e.source], targets: [e.target],
          labels: [{text: e.label, width: Math.min(160, size * 8 + 20), height: 36}]};
      })
    });
    result.push(graph);
  }
  process.stdout.write(JSON.stringify(result));
}
layout(JSON.parse(require('node:fs').readFileSync(0, 'utf8'))).catch(err => {
  console.error(err.message);
  process.exitCode = 1;
});
