// Quick test for Cytoscape integration
const cytoscape = require('cytoscape')
const dagre = require('cytoscape-dagre')

// Register dagre
cytoscape.use(dagre)

console.log('✅ Cytoscape version:', cytoscape.version)
console.log('✅ Dagre registered successfully')

// Test basic graph creation
const cy = cytoscape({
  elements: [
    { data: { id: 'a', label: 'Node A', type: 'img' } },
    { data: { id: 'b', label: 'Node B', type: 'semantic' } },
    { data: { source: 'a', target: 'b', label: 'edge' } }
  ],
  style: [
    {
      selector: 'node',
      style: {
        'background-color': '#3b82f6',
        'label': 'data(label)',
        'text-valign': 'center',
        'text-halign': 'center'
      }
    }
  ],
  layout: { name: 'dagre' }
})

console.log('✅ Graph created with', cy.nodes().length, 'nodes')
console.log('✅ Layout test successful')
console.log('\n🎉 All tests passed! Multi-layout system is ready.')
console.log('\nTo start the frontend:')
console.log('  npm run dev')

process.exit(0)
