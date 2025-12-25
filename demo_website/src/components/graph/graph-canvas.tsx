import { Html, Line, OrbitControls } from "@react-three/drei"
import { Canvas } from "@react-three/fiber"
import { Suspense, useMemo } from "react"
import { GraphEdge, GraphNode, GraphPayload } from "../../lib/types"

export function GraphCanvas({
  graph,
  selectedId,
  onSelect
}: {
  graph: GraphPayload | null
  selectedId: string
  onSelect: (id: string) => void
}) {
  const positioned = useMemo(() => positionNodes(graph?.nodes || []), [graph])
  const edgeLines = useMemo(() => buildEdgeLines(graph?.edges || [], positioned), [graph, positioned])

  return (
    <Canvas camera={{ position: [0, 12, 42], fov: 50 }} style={{ background: "#09090b" }}>
      <color attach="background" args={["#09090b"]} />
      <ambientLight intensity={0.6} />
      <directionalLight position={[10, 12, 10]} intensity={0.5} />
      <gridHelper args={[120, 20, "#18181b", "#18181b"]} position={[0, -6, 0]} />
      <Suspense fallback={null}>
        {edgeLines.map(edge => (
          <Line
            key={edge.id}
            points={edge.points}
            color={edge.id === selectedId ? "#ff9f43" : "#4da3ff"}
            opacity={0.5}
            transparent
            lineWidth={1}
          />
        ))}
        {positioned.map(node => (
          <NodeMesh
            key={node.id}
            node={node}
            isActive={node.id === selectedId}
            onSelect={onSelect}
          />
        ))}
      </Suspense>
      <OrbitControls enablePan enableZoom enableRotate />
    </Canvas>
  )
}

function NodeMesh({ node, isActive, onSelect }: { node: PositionedNode; isActive: boolean; onSelect: (id: string) => void }) {
  const color = NODE_COLORS[node.kind] || "#9aa4ff"
  const radius = isActive ? 0.9 : 0.65
  const label = isActive ? node.label || node.kind : node.kind
  return (
    <group position={node.position}>
      <mesh onPointerDown={() => onSelect(node.id)}>
        {renderGeometry(node.kind, radius)}
        <meshStandardMaterial 
          color={color} 
          emissive={isActive ? color : "#000000"} 
          emissiveIntensity={isActive ? 0.4 : 0.1}
          roughness={0.3} 
          metalness={0.2}
        />
      </mesh>
      {/* Label positioned BELOW the node */}
      <Html 
        position={[0, -1.2, 0]} 
        center 
        distanceFactor={28} 
        style={{ pointerEvents: "none" }}
      >
        <div 
          className="px-1.5 py-0.5 rounded text-[10px] font-medium uppercase tracking-wide shadow-md"
          style={{ 
            backgroundColor: color, 
            color: "#000",
            whiteSpace: "nowrap"
          }}
        >
          {label}
        </div>
      </Html>
    </group>
  )
}

function renderGeometry(kind: GraphNode["kind"], radius: number) {
  switch (kind) {
    case "segment":
      return <boxGeometry args={[radius * 1.4, radius * 0.8, radius * 1.2]} />
    case "event":
      return <octahedronGeometry args={[radius, 0]} />
    case "entity":
      return <sphereGeometry args={[radius, 32, 32]} />
    case "place":
      return <torusGeometry args={[radius * 0.7, radius * 0.28, 16, 48]} />
    case "utterance":
      return <coneGeometry args={[radius * 0.8, radius * 1.6, 24]} />
    case "evidence":
      return <dodecahedronGeometry args={[radius * 0.85, 0]} />
    default:
      return <sphereGeometry args={[radius, 24, 24]} />
  }
}

function positionNodes(nodes: GraphNode[]): PositionedNode[] {
  if (!nodes.length) return []
  const times = nodes.map(n => n.time).filter((t): t is number => typeof t === "number" && !Number.isNaN(t))
  const min = Math.min(...times, 0)
  const max = Math.max(...times, 1)
  const span = Math.max(max - min, 1)
  return nodes.map((node, idx) => {
    const tNorm = node.time === null ? 0 : (node.time - min) / span
    const x = tNorm * 50 - 25
    const y = KIND_HEIGHT[node.kind] ?? 0
    const z = ((idx % 7) - 3) * 2.2
    return {
      ...node,
      position: [x, y, z] as [number, number, number]
    }
  })
}

function buildEdgeLines(edges: GraphEdge[], nodes: PositionedNode[]) {
  const lookup = new Map(nodes.map(n => [n.id, n.position]))
  const lines: { id: string; points: [number, number, number][] }[] = []
  edges.forEach(edge => {
    const a = lookup.get(edge.source)
    const b = lookup.get(edge.target)
    if (!a || !b) return
    lines.push({ id: edge.id, points: [a, b] })
  })
  return lines
}

const KIND_HEIGHT: Record<string, number> = {
  segment: 0,
  event: 2.5,
  entity: 5,
  place: 3.5,
  utterance: 1.5,
  evidence: -1
}

const NODE_COLORS: Record<string, string> = {
  segment: "#38bdf8",   // Sky blue
  event: "#a78bfa",     // Violet
  entity: "#fbbf24",    // Amber/Gold
  place: "#34d399",     // Emerald green
  utterance: "#f472b6", // Pink
  evidence: "#60a5fa"   // Light blue
}

interface PositionedNode extends GraphNode {
  position: [number, number, number]
}
