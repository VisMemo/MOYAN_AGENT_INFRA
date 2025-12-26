import { Card, CardBody, CardHeader, Chip, Divider, ScrollShadow, Tooltip } from "@nextui-org/react"
import { useMemo } from "react"
import { EntityEquivalence, GraphPayload, SemanticTimelineItem } from "../lib/types"
import { buildSemanticTimeline } from "../lib/api"

interface SemanticPanelProps {
  graph: GraphPayload | null
  equivalences: EntityEquivalence[]
  episodicFacts: string[]
  semanticFacts: string[]
  onSelectNode?: (id: string) => void
  selectedNodeId?: string
  className?: string
}

export function SemanticPanel({
  graph,
  equivalences,
  episodicFacts,
  semanticFacts,
  onSelectNode,
  selectedNodeId,
  className = ""
}: SemanticPanelProps) {
  const timeline = useMemo(() => buildSemanticTimeline(graph), [graph])
  const hasContent = timeline.length > 0 || equivalences.length > 0 || episodicFacts.length > 0 || semanticFacts.length > 0

  if (!hasContent) {
    return (
      <Card className={`bg-zinc-900/50 backdrop-blur-md border border-white/10 shadow-lg ${className}`}>
        <CardHeader className="text-sm font-semibold text-zinc-200 flex items-center justify-between">
          <span>VLM 语义输出</span>
          <Chip size="sm" variant="bordered" color="default">等待数据</Chip>
        </CardHeader>
        <Divider className="border-white/10" />
        <CardBody className="flex items-center justify-center h-32">
          <span className="text-xs text-zinc-500">视频处理完成后将显示 VLM 语义分析结果</span>
        </CardBody>
      </Card>
    )
  }

  return (
    <Card className={`bg-zinc-900/50 backdrop-blur-md border border-white/10 shadow-lg ${className}`}>
      <CardHeader className="text-sm font-semibold text-zinc-200 flex items-center justify-between">
        <span>VLM 语义输出</span>
        <div className="flex items-center gap-2">
          <Chip size="sm" variant="flat" color="secondary">{timeline.length} 事件</Chip>
          {equivalences.length > 0 && (
            <Chip size="sm" variant="flat" color="warning">{equivalences.length} 身份</Chip>
          )}
        </div>
      </CardHeader>
      <Divider className="border-white/10" />
      <CardBody className="p-0">
        <ScrollShadow className="h-full max-h-[400px]">
          <div className="p-3 space-y-4">
            {/* Entity Equivalence Mappings */}
            {equivalences.length > 0 && (
              <div className="space-y-2">
                <div className="flex items-center gap-2">
                  <span className="text-xs font-medium uppercase tracking-wider text-zinc-500">身份映射</span>
                  <Chip size="sm" variant="dot" color="warning">{equivalences.length}</Chip>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  {equivalences.map(eq => (
                    <div
                      key={eq.id}
                      className="flex items-center justify-between rounded-md border border-white/10 bg-black/20 px-2 py-1.5 hover:bg-white/5 transition-colors cursor-pointer"
                      onClick={() => onSelectNode?.(eq.sourceId)}
                    >
                      <div className="flex items-center gap-2">
                        <span className={`text-[10px] px-1.5 py-0.5 rounded ${eq.sourceType === "face" ? "bg-amber-500/20 text-amber-400" : "bg-blue-500/20 text-blue-400"}`}>
                          {eq.sourceType === "face" ? "👤" : "🎤"}
                        </span>
                        <span className="text-xs font-mono text-zinc-400">{eq.sourceId}</span>
                      </div>
                      <div className="flex items-center gap-1.5">
                        <span className="text-xs text-zinc-300">→</span>
                        <span className="text-xs font-medium text-white">{eq.targetName}</span>
                        <Tooltip content={`置信度: ${(eq.confidence * 100).toFixed(0)}%`}>
                          <span className={`text-[9px] px-1 py-0.5 rounded ${eq.status === "approved" ? "bg-emerald-500/20 text-emerald-400" : eq.status === "pending" ? "bg-yellow-500/20 text-yellow-400" : "bg-red-500/20 text-red-400"}`}>
                            {eq.status === "approved" ? "✓" : eq.status === "pending" ? "?" : "✗"}
                          </span>
                        </Tooltip>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Semantic Timeline */}
            {timeline.length > 0 && (
              <div className="space-y-2">
                <div className="flex items-center gap-2">
                  <span className="text-xs font-medium uppercase tracking-wider text-zinc-500">语义时间线</span>
                  <Chip size="sm" variant="dot" color="secondary">{timeline.length}</Chip>
                </div>
                <div className="space-y-1.5">
                  {timeline.slice(0, 15).map((item, idx) => (
                    <SemanticTimelineCard
                      key={item.id || idx}
                      item={item}
                      isSelected={selectedNodeId === item.id}
                      onSelect={() => onSelectNode?.(item.id)}
                    />
                  ))}
                  {timeline.length > 15 && (
                    <div className="text-[10px] text-zinc-500 text-center py-1">
                      还有 {timeline.length - 15} 个事件...
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* Episodic Facts */}
            {episodicFacts.length > 0 && (
              <div className="space-y-2">
                <div className="flex items-center gap-2">
                  <span className="text-xs font-medium uppercase tracking-wider text-zinc-500">情节记忆</span>
                  <Chip size="sm" variant="dot" color="primary">{episodicFacts.length}</Chip>
                </div>
                <div className="space-y-1">
                  {episodicFacts.slice(0, 8).map((fact, idx) => (
                    <div key={idx} className="text-xs text-zinc-300 leading-relaxed pl-2 border-l-2 border-blue-500/30">
                      {fact}
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Semantic Facts */}
            {semanticFacts.length > 0 && (
              <div className="space-y-2">
                <div className="flex items-center gap-2">
                  <span className="text-xs font-medium uppercase tracking-wider text-zinc-500">语义知识</span>
                  <Chip size="sm" variant="dot" color="success">{semanticFacts.length}</Chip>
                </div>
                <div className="space-y-1">
                  {semanticFacts.slice(0, 8).map((fact, idx) => (
                    <div key={idx} className="text-xs text-zinc-300 leading-relaxed pl-2 border-l-2 border-emerald-500/30">
                      {fact}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </ScrollShadow>
      </CardBody>
    </Card>
  )
}

function SemanticTimelineCard({
  item,
  isSelected,
  onSelect
}: {
  item: SemanticTimelineItem
  isSelected: boolean
  onSelect: () => void
}) {
  const hasEventType = item.eventType && item.eventType !== "null"
  const hasAction = item.action && item.action !== "null"
  const hasActor = item.actorTag && item.actorTag !== "null"

  return (
    <div
      className={`rounded-md border px-2.5 py-2 cursor-pointer transition-all ${isSelected ? "border-violet-500/50 bg-violet-500/10" : "border-white/10 bg-black/20 hover:bg-white/5"}`}
      onClick={onSelect}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex-1 min-w-0">
          <p className="text-xs text-zinc-200 leading-relaxed line-clamp-2">{item.text}</p>
          {(hasEventType || hasAction || hasActor) && (
            <div className="flex flex-wrap gap-1 mt-1.5">
              {hasEventType && (
                <span className="text-[9px] px-1.5 py-0.5 rounded bg-violet-500/20 text-violet-300 font-medium">
                  {item.eventType}
                </span>
              )}
              {hasAction && (
                <span className="text-[9px] px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 font-medium">
                  {item.action}
                </span>
              )}
              {hasActor && (
                <span className="text-[9px] px-1.5 py-0.5 rounded bg-blue-500/20 text-blue-300 font-medium">
                  👤 {item.actorTag}
                </span>
              )}
            </div>
          )}
        </div>
        <div className="flex flex-col items-end gap-1 shrink-0">
          {item.timestamp !== null && item.timestamp !== undefined && (
            <span className="text-[10px] text-zinc-500 font-mono">
              {formatTime(item.timestamp)}
            </span>
          )}
          {item.importance !== null && item.importance !== undefined && (
            <ImportanceIndicator value={item.importance} />
          )}
        </div>
      </div>
    </div>
  )
}

function ImportanceIndicator({ value }: { value: number }) {
  const level = Math.min(5, Math.max(1, Math.ceil(value * 5)))
  const colors = ["bg-zinc-600", "bg-zinc-500", "bg-yellow-500", "bg-orange-500", "bg-red-500"]
  return (
    <Tooltip content={`重要性: ${(value * 100).toFixed(0)}%`}>
      <div className="flex gap-0.5">
        {Array.from({ length: 5 }).map((_, i) => (
          <div
            key={i}
            className={`w-1 h-2 rounded-sm ${i < level ? colors[level - 1] : "bg-zinc-700"}`}
          />
        ))}
      </div>
    </Tooltip>
  )
}

function formatTime(seconds: number): string {
  if (seconds < 60) return `${seconds.toFixed(1)}s`
  const mins = Math.floor(seconds / 60)
  const secs = seconds % 60
  return `${mins}:${secs.toFixed(0).padStart(2, "0")}`
}

