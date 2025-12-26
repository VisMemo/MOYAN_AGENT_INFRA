import { Card, CardBody, CardHeader, Chip, Divider, Switch, Tooltip } from "@nextui-org/react"
import { useMemo, useState } from "react"
import { VectorPoint } from "../lib/types"

export function QdrantVizPanel({
  points,
  selectedNodeId,
  onSelect,
  className
}: {
  points: VectorPoint[]
  selectedNodeId: string
  onSelect: (id: string) => void
  className?: string
}) {
  const [showEdges, setShowEdges] = useState(true)
  const [viewMode, setViewMode] = useState<"2d" | "depth">("2d")
  const topPoints = useMemo(
    () => [...points].sort((a, b) => (b.score ?? 0) - (a.score ?? 0)).slice(0, 120),
    [points]
  )
  const kindSet = useMemo(() => {
    const kinds = new Set<string>()
    topPoints.forEach(p => {
      if (p.kind) kinds.add(p.kind)
    })
    return Array.from(kinds)
  }, [topPoints])

  const anchor = topPoints.reduce<VectorPoint | null>((acc, p) => {
    if (!acc) return p
    if ((p.score ?? 0) > (acc.score ?? 0)) return p
    return acc
  }, null)

  const edges = useMemo(() => {
    if (!showEdges || !anchor) return []
    return topPoints
      .filter(p => p.id !== anchor.id)
      .map(p => ({
        id: `${anchor.id}-${p.id}`,
        x1: normalize(p.x),
        y1: normalize(p.y),
        x2: normalize(anchor.x),
        y2: normalize(anchor.y)
      }))
  }, [showEdges, anchor, topPoints])

  return (
    <Card className={`bg-zinc-900/50 backdrop-blur-md border border-white/10 shadow-lg ${className ?? ""}`}>
      <CardHeader className="flex items-center justify-between text-sm font-semibold text-zinc-200">
        <div className="flex items-center gap-2">
          <span>Qdrant 可视化</span>
          <Chip size="sm" variant="flat" color="primary">
            {points.length} 向量
          </Chip>
        </div>
        <div className="flex items-center gap-3 text-[12px] text-zinc-400">
          <Switch size="sm" isSelected={showEdges} onValueChange={setShowEdges}>
            近邻连线
          </Switch>
          <button
            type="button"
            onClick={() => setViewMode(prev => (prev === "2d" ? "depth" : "2d"))}
            className="px-2 py-1 rounded border border-white/10 text-xs text-zinc-200 hover:border-white/30"
          >
            {viewMode === "2d" ? "2D" : "带深度"}
          </button>
        </div>
      </CardHeader>
      <Divider className="border-white/10" />
      <CardBody className="space-y-3">
        <div className="relative h-64 w-full rounded-lg border border-white/5 bg-gradient-to-br from-zinc-950 to-zinc-900 overflow-hidden">
          <GridLines />
          <svg className="absolute inset-0 w-full h-full pointer-events-none">
            {edges.map(edge => (
              <line
                key={edge.id}
                x1={`${edge.x1}%`}
                y1={`${edge.y1}%`}
                x2={`${edge.x2}%`}
                y2={`${edge.y2}%`}
                stroke="rgba(99, 102, 241, 0.35)"
                strokeWidth="1"
              />
            ))}
          </svg>
          {topPoints.map(p => {
            const size = Math.max(6, Math.min(14, ((p.score ?? 0.5) + 0.2) * 12))
            const isSelected = selectedNodeId && (p.targetId === selectedNodeId || p.id === selectedNodeId)
            const depth = viewMode === "depth" ? (p.z ?? 50) : 50
            return (
            <Tooltip key={p.id} content={p.label} placement="top" delay={0} closeDelay={0} motionProps={{ variants: {} }}>
                <button
                  type="button"
                  onClick={() => p.targetId && onSelect(p.targetId)}
                  style={{
                    left: `${normalize(p.x)}%`,
                    top: `${normalize(p.y)}%`,
                    width: `${size * (isSelected ? 1.2 : 1)}px`,
                    height: `${size * (isSelected ? 1.2 : 1)}px`,
                    transform: `translate(-50%, -50%)`,
                    boxShadow: `0 0 0 1px rgba(255,255,255,0.1), 0 12px 24px rgba(0,0,0,0.35)`
                  }}
                  className="absolute rounded-full border border-white/20 transition-all duration-150"
                >
                  <span
                    className="block w-full h-full rounded-full"
                    style={{
                      background: colorForKind(p.kind),
                      opacity: viewMode === "depth" ? Math.min(1, depth / 100) : 0.9
                    }}
                  />
                </button>
              </Tooltip>
            )
          })}
          {anchor ? (
            <div className="absolute left-2 top-2 text-[11px] text-emerald-300 bg-emerald-500/10 border border-emerald-500/30 px-2 py-1 rounded">
              Top anchor: {anchor.label.slice(0, 32)}
            </div>
          ) : null}
        </div>
        {kindSet.length ? (
          <div className="flex flex-wrap gap-2 text-[11px] text-zinc-400">
            {kindSet.map(k => (
              <span key={k} className="inline-flex items-center gap-1 px-2 py-1 rounded-full border border-white/10">
                <span className="w-2 h-2 rounded-full" style={{ background: colorForKind(k) }} />
                {k}
              </span>
            ))}
          </div>
        ) : null}
        <p className="text-[11px] text-zinc-500">
          点击节点可联动 3D 图。散点位置基于时间/分数归一化；连线以最高分节点为锚展示近邻。
        </p>
      </CardBody>
    </Card>
  )
}

function GridLines() {
  const lines = new Array(6).fill(0)
  return (
    <svg className="absolute inset-0 w-full h-full opacity-40">
      {lines.map((_, i) => {
        const pct = (i / (lines.length - 1)) * 100
        return (
          <g key={i}>
            <line x1={`${pct}%`} y1="0%" x2={`${pct}%`} y2="100%" stroke="#18181b" strokeWidth="1" />
            <line x1="0%" y1={`${pct}%`} x2="100%" y2={`${pct}%`} stroke="#18181b" strokeWidth="1" />
          </g>
        )
      })}
    </svg>
  )
}

function colorForKind(kind?: string) {
  const map: Record<string, string> = {
    event: "#a78bfa",
    entity: "#fbbf24",
    utterance: "#f472b6",
    evidence: "#60a5fa",
    segment: "#38bdf8",
    place: "#34d399",
    audio: "#22d3ee",
    image: "#fb7185"
  }
  return map[kind || ""] || "#8b5cf6"
}

function normalize(v: number | undefined) {
  if (typeof v !== "number" || Number.isNaN(v)) return 50
  return Math.min(100, Math.max(0, v))
}
