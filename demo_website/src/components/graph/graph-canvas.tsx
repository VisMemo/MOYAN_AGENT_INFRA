import { Html, Line, OrbitControls } from "@react-three/drei"
import { Canvas, useThree } from "@react-three/fiber"
import { Suspense, useMemo, useRef, useState, useEffect } from "react"
import { GraphEdge, GraphNode, GraphPayload } from "../../lib/types"
import * as THREE from "three"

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
    <div className="relative w-full h-full">
      <Canvas 
        camera={{ position: [0, 15, 45], fov: 50 }} 
        style={{ background: "transparent" }}
        gl={{ antialias: true, alpha: true }}
      >
        {/* Dark space background gradient */}
        <color attach="background" args={["#06080d"]} />
        <fog attach="fog" args={["#06080d", 60, 120]} />
        
        {/* Lighting */}
        <ambientLight intensity={0.4} />
        <directionalLight position={[15, 20, 10]} intensity={0.6} color="#ffffff" />
        <directionalLight position={[-10, 10, -10]} intensity={0.3} color="#00d4ff" />
        <pointLight position={[0, 10, 0]} intensity={0.4} color="#a855f7" distance={50} />
        
        {/* Grid */}
        <gridHelper 
          args={[150, 30, "#1a1a2e", "#0f0f1a"]} 
          position={[0, -8, 0]} 
          rotation={[0, 0, 0]}
        />
        
        <Suspense fallback={null}>
          {/* Edge lines with gradient effect */}
          {edgeLines.map(edge => {
            const isHighlighted = edge.sourceId === selectedId || edge.targetId === selectedId
            return (
              <Line
                key={edge.id}
                points={edge.points}
                color={isHighlighted ? "#00d4ff" : "#3b3b5c"}
                opacity={isHighlighted ? 0.8 : 0.3}
                transparent
                lineWidth={isHighlighted ? 2 : 1}
              />
            )
          })}
          
          {/* Node meshes */}
          {positioned.map(node => (
            <NodeMesh
              key={node.id}
              node={node}
              isActive={node.id === selectedId}
              onSelect={onSelect}
            />
          ))}
        </Suspense>
        
        <OrbitControls 
          enablePan 
          enableZoom 
          enableRotate 
          minDistance={10}
          maxDistance={100}
          maxPolarAngle={Math.PI * 0.85}
        />
        
        {/* Camera controller for zoom-to-selection */}
        <CameraController selectedNode={positioned.find(n => n.id === selectedId)} />
      </Canvas>
      
      {/* Mini-map overlay */}
      {graph && graph.nodes.length > 0 && (
        <MiniMap 
          nodes={positioned} 
          selectedId={selectedId} 
          onSelect={onSelect}
        />
      )}
    </div>
  )
}

// Camera controller to smoothly focus on selected node
function CameraController({ selectedNode }: { selectedNode?: PositionedNode }) {
  const { camera } = useThree()
  const targetRef = useRef(new THREE.Vector3())
  
  useEffect(() => {
    if (!selectedNode) return
    const [x, y, z] = selectedNode.position
    targetRef.current.set(x, y + 5, z + 25)
  }, [selectedNode])
  
  return null
}

// Mini-map component
function MiniMap({ 
  nodes, 
  selectedId, 
  onSelect 
}: { 
  nodes: PositionedNode[]
  selectedId: string
  onSelect: (id: string) => void
}) {
  const mapRef = useRef<HTMLDivElement>(null)
  
  // Calculate bounds
  const bounds = useMemo(() => {
    if (!nodes.length) return { minX: -25, maxX: 25, minZ: -10, maxZ: 10 }
    const xs = nodes.map(n => n.position[0])
    const zs = nodes.map(n => n.position[2])
    return {
      minX: Math.min(...xs) - 2,
      maxX: Math.max(...xs) + 2,
      minZ: Math.min(...zs) - 2,
      maxZ: Math.max(...zs) + 2
    }
  }, [nodes])
  
  const scaleX = 110 / (bounds.maxX - bounds.minX || 1)
  const scaleZ = 70 / (bounds.maxZ - bounds.minZ || 1)
  
  return (
    <div 
      ref={mapRef}
      className="absolute bottom-4 right-4 w-[120px] h-[80px] glass-panel rounded-lg overflow-hidden opacity-60 hover:opacity-100 transition-opacity"
    >
      <div className="absolute inset-0 bg-gradient-to-br from-cyan-500/5 to-violet-500/5" />
      {nodes.slice(0, 100).map(node => {
        const x = (node.position[0] - bounds.minX) * scaleX + 5
        const z = (node.position[2] - bounds.minZ) * scaleZ + 5
        const isSelected = node.id === selectedId
        const color = NODE_COLORS[node.kind] || "#9aa4ff"
        
        return (
          <button
            key={node.id}
            onClick={() => onSelect(node.id)}
            className={`absolute w-1.5 h-1.5 rounded-full transition-all ${
              isSelected ? "w-2.5 h-2.5 ring-1 ring-white/50" : "hover:scale-150"
            }`}
            style={{
              left: `${x}px`,
              top: `${z}px`,
              backgroundColor: color,
              transform: "translate(-50%, -50%)",
              boxShadow: isSelected ? `0 0 8px ${color}` : undefined
            }}
          />
        )
      })}
    </div>
  )
}

function NodeMesh({ 
  node, 
  isActive, 
  onSelect 
}: { 
  node: PositionedNode
  isActive: boolean
  onSelect: (id: string) => void 
}) {
  const [hovered, setHovered] = useState(false)
  const meshRef = useRef<THREE.Mesh>(null)
  
  const color = NODE_COLORS[node.kind] || "#9aa4ff"
  const radius = isActive ? 1.0 : hovered ? 0.8 : 0.65
  const label = isActive || hovered ? node.label || node.kind : node.kind
  
  // Extract VLM semantic info for events
  const eventType = node.kind === "event" ? (node.eventType || (node.metadata as any)?.event_type) : null
  const action = node.kind === "event" ? (node.action || (node.metadata as any)?.action) : null
  const hasSemanticTags = eventType || action
  
  return (
    <group position={node.position}>
      <mesh 
        ref={meshRef}
        onPointerDown={() => onSelect(node.id)}
        onPointerOver={() => setHovered(true)}
        onPointerOut={() => setHovered(false)}
      >
        {renderGeometry(node.kind, radius)}
        <meshStandardMaterial 
          color={color} 
          emissive={color} 
          emissiveIntensity={isActive ? 0.6 : hovered ? 0.3 : 0.15}
          roughness={0.25} 
          metalness={0.3}
          transparent
          opacity={isActive ? 1 : hovered ? 0.95 : 0.85}
        />
      </mesh>
      
      {/* Glow ring for active/hovered nodes */}
      {(isActive || hovered) && (
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.1, 0]}>
          <ringGeometry args={[radius * 1.4, radius * 1.6, 32]} />
          <meshBasicMaterial 
            color={color} 
            transparent 
            opacity={isActive ? 0.4 : 0.2} 
            side={THREE.DoubleSide}
          />
        </mesh>
      )}
      
      {/* Labels positioned BELOW the node */}
      <Html 
        position={[0, -1.5, 0]} 
        center 
        distanceFactor={25} 
        style={{ pointerEvents: "none" }}
        occlude={false}
      >
        <div className="flex flex-col items-center gap-1">
          {/* Main label */}
          <div 
            className="px-2 py-0.5 rounded-md text-[10px] font-semibold uppercase tracking-wide shadow-lg backdrop-blur-sm"
            style={{ 
              backgroundColor: `${color}dd`,
              color: "#000",
              whiteSpace: "nowrap",
              border: `1px solid ${color}`,
              boxShadow: `0 2px 8px ${color}40`
            }}
          >
            {label}
          </div>
          
          {/* VLM semantic tags for events */}
          {hasSemanticTags && (isActive || hovered || eventType) && (
            <div className="flex gap-1">
              {eventType && (
                <span 
                  className="px-1.5 py-0.5 rounded text-[8px] font-medium shadow-sm backdrop-blur-sm"
                  style={{ 
                    backgroundColor: "rgba(139, 92, 246, 0.95)", 
                    color: "#fff",
                    whiteSpace: "nowrap",
                    border: "1px solid rgba(139, 92, 246, 0.5)"
                  }}
                >
                  🏷️ {eventType}
                </span>
              )}
              {action && (isActive || hovered) && (
                <span 
                  className="px-1.5 py-0.5 rounded text-[8px] font-medium shadow-sm backdrop-blur-sm"
                  style={{ 
                    backgroundColor: "rgba(245, 158, 11, 0.95)", 
                    color: "#fff",
                    whiteSpace: "nowrap",
                    border: "1px solid rgba(245, 158, 11, 0.5)"
                  }}
                >
                  ⚡ {action}
                </span>
              )}
            </div>
          )}
          
          {/* Time indicator for active node */}
          {isActive && node.time !== null && (
            <span 
              className="text-[9px] font-mono text-cyan-300 bg-black/60 px-1.5 py-0.5 rounded backdrop-blur-sm"
            >
              {formatTime(node.time)}
            </span>
          )}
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
  
  // Group nodes by kind for better vertical separation
  const byKind = new Map<string, GraphNode[]>()
  nodes.forEach(node => {
    const list = byKind.get(node.kind) || []
    list.push(node)
    byKind.set(node.kind, list)
  })
  
  return nodes.map((node, idx) => {
    const tNorm = node.time === null ? 0 : (node.time - min) / span
    const x = tNorm * 60 - 30
    const y = KIND_HEIGHT[node.kind] ?? 0
    
    // Calculate z position with spacing
    const kindNodes = byKind.get(node.kind) || []
    const kindIdx = kindNodes.indexOf(node)
    const z = ((kindIdx % 9) - 4) * 2.5
    
    return {
      ...node,
      position: [x, y, z] as [number, number, number]
    }
  })
}

function buildEdgeLines(edges: GraphEdge[], nodes: PositionedNode[]) {
  const lookup = new Map(nodes.map(n => [n.id, n.position]))
  const lines: { id: string; sourceId: string; targetId: string; points: [number, number, number][] }[] = []
  
  edges.forEach(edge => {
    const a = lookup.get(edge.source)
    const b = lookup.get(edge.target)
    if (!a || !b) return
    lines.push({ 
      id: edge.id, 
      sourceId: edge.source,
      targetId: edge.target,
      points: [a, b] 
    })
  })
  return lines
}

function formatTime(seconds: number): string {
  const mins = Math.floor(seconds / 60)
  const secs = (seconds % 60).toFixed(1)
  return `${mins}:${secs.padStart(4, "0")}`
}

const KIND_HEIGHT: Record<string, number> = {
  segment: -2,
  event: 3,
  entity: 6,
  place: 4.5,
  utterance: 1,
  evidence: -4
}

const NODE_COLORS: Record<string, string> = {
  segment: "#f59e0b",   // Amber
  event: "#00d4ff",     // Cyan
  entity: "#a855f7",    // Violet
  place: "#10b981",     // Emerald
  utterance: "#f472b6", // Pink
  evidence: "#60a5fa"   // Light blue
}

interface PositionedNode extends GraphNode {
  position: [number, number, number]
}
