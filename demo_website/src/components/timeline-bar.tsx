import { useState, useMemo } from "react"
import { Button, Input, Tooltip } from "@nextui-org/react"
import { GraphPayload, QuickAnswerState, SearchHit, TimeSlice } from "../lib/types"

interface TimelineBarProps {
  graph: GraphPayload | null
  selectedNodeId: string
  onSelectNode: (id: string) => void
  // Search
  onSearch: (params: { query: string; mode: "semantic" | "speech" | "object" }) => void
  isSearching: boolean
  searchResults: SearchHit[]
  // Quick questions
  quickAnswer: QuickAnswerState | null
  isQuickRunning: boolean
  onQuickQuestion: (kind: "speech_ai" | "object_red_cup" | "arrive_home" | "use_phone") => void
  // Node type filters
  visibleKinds: Set<string>
  onToggleKind: (kind: string) => void
  // TimeSlice
  onSelectTimeSlice?: (ts: TimeSlice) => void
  selectedTimeSliceId?: string
}

const NODE_KINDS = [
  { id: "event", label: "事件", color: "cyan" },
  { id: "entity", label: "实体", color: "violet" },
  { id: "segment", label: "片段", color: "amber" },
  { id: "place", label: "地点", color: "emerald" }
]

const QUICK_QUESTIONS = [
  { id: "speech_ai" as const, label: "提到 AI?", icon: "🎤" },
  { id: "object_red_cup" as const, label: "红色杯子?", icon: "🔍" },
  { id: "arrive_home" as const, label: "回家后?", icon: "🏠" },
  { id: "use_phone" as const, label: "玩手机?", icon: "📱" }
]

export function TimelineBar({
  graph,
  selectedNodeId,
  onSelectNode,
  onSearch,
  isSearching,
  searchResults,
  quickAnswer,
  isQuickRunning,
  onQuickQuestion,
  visibleKinds,
  onToggleKind,
  onSelectTimeSlice,
  selectedTimeSliceId
}: TimelineBarProps) {
  const [searchQuery, setSearchQuery] = useState("")
  const [searchExpanded, setSearchExpanded] = useState(false)
  const [showSearchResults, setShowSearchResults] = useState(false)
  const [showTimeSlices, setShowTimeSlices] = useState(true)

  // Build timeline data from graph
  const timelineData = useMemo(() => {
    if (!graph) return { events: [], timeslices: [], minTime: 0, maxTime: 1 }
    const events = graph.nodes
      .filter(n => n.kind === "event" && typeof n.time === "number")
      .sort((a, b) => (a.time ?? 0) - (b.time ?? 0))
    const times = events.map(e => e.time ?? 0)
    // Also consider timeslice boundaries for time range
    const tsStarts = graph.timeslices.filter(ts => ts.start !== null).map(ts => ts.start as number)
    const tsEnds = graph.timeslices.filter(ts => ts.end !== null).map(ts => ts.end as number)
    const allTimes = [...times, ...tsStarts, ...tsEnds]
    const minTime = allTimes.length ? Math.min(...allTimes) : 0
    const maxTime = allTimes.length ? Math.max(...allTimes) : 1
    // Filter timeslices that have valid time ranges
    const timeslices = graph.timeslices.filter(ts => ts.start !== null && ts.end !== null)
    return { events, timeslices, minTime, maxTime }
  }, [graph])

  const handleSearch = () => {
    if (!searchQuery.trim()) return
    onSearch({ query: searchQuery.trim(), mode: "semantic" })
    setSearchExpanded(false)
    setShowSearchResults(true)  // Show results panel after search
  }

  // Resolve target node ID from search hit
  const resolveHitTarget = (hit: SearchHit): string => {
    if (!graph) return ""
    const meta = (hit.entry?.metadata as Record<string, unknown>) || {}
    const candidates = [
      meta.event_id,
      meta.segment_id,
      meta.entity_id,
      hit.entry?.id,
      hit.id
    ].filter((v): v is string => typeof v === "string" && v.length > 0)
    for (const cand of candidates) {
      if (graph.nodes.some(n => n.id === cand)) return cand
    }
    return candidates[0] || ""
  }

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter") {
      handleSearch()
    } else if (e.key === "Escape") {
      setSearchExpanded(false)
    }
  }

  // Calculate selected node position on timeline
  const selectedNode = graph?.nodes.find(n => n.id === selectedNodeId)
  const selectedPosition = selectedNode?.time !== null && selectedNode?.time !== undefined
    ? ((selectedNode.time - timelineData.minTime) / (timelineData.maxTime - timelineData.minTime || 1)) * 100
    : null

  return (
    <footer className="fixed bottom-0 left-0 right-0 h-[var(--timeline-height)] z-30 timeline-bar border-t border-white/5">
      <div className="h-full max-w-7xl mx-auto px-4 flex items-center gap-4">
        {/* Node type filters */}
        <div className="flex items-center gap-1.5">
          {NODE_KINDS.map(kind => {
            const isActive = visibleKinds.has(kind.id)
            const count = graph?.nodes.filter(n => n.kind === kind.id).length ?? 0
            return (
              <button
                key={kind.id}
                title={`${isActive ? "隐藏" : "显示"}${kind.label}`}
                onClick={() => onToggleKind(kind.id)}
                className={`px-2 py-1 rounded text-[10px] font-medium transition-all flex items-center gap-1 ${
                  isActive
                    ? `bg-${kind.color}-500/20 text-${kind.color}-300 border border-${kind.color}-500/30`
                    : "bg-white/5 text-zinc-600 border border-white/5 hover:bg-white/10"
                }`}
                style={{
                  backgroundColor: isActive ? `rgba(var(--color-${kind.color}), 0.2)` : undefined
                }}
              >
                {kind.label}
                <span className="font-mono">{count}</span>
              </button>
            )
          })}
          {/* TimeSlice toggle */}
          <button
            title={`${showTimeSlices ? "隐藏" : "显示"}时间片`}
            onClick={() => setShowTimeSlices(!showTimeSlices)}
            className={`px-2 py-1 rounded text-[10px] font-medium transition-all flex items-center gap-1 ${
              showTimeSlices
                ? "bg-violet-500/20 text-violet-300 border border-violet-500/30"
                : "bg-white/5 text-zinc-600 border border-white/5 hover:bg-white/10"
            }`}
          >
            <svg className="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            时间片
            <span className="font-mono">{timelineData.timeslices.length}</span>
          </button>
        </div>

        {/* Timeline scrubber */}
        <div className="flex-1 relative h-6">
          <div className="absolute inset-x-0 top-1/2 -translate-y-1/2 h-1 bg-white/10 rounded-full overflow-hidden">
            <div className="timeline-scrubber h-full" style={{ width: "100%" }} />
          </div>

          {/* TimeSlice region markers */}
          {showTimeSlices && timelineData.timeslices.slice(0, 50).map(ts => {
            const startPos = ((ts.start ?? 0) - timelineData.minTime) / (timelineData.maxTime - timelineData.minTime || 1) * 100
            const endPos = ((ts.end ?? 0) - timelineData.minTime) / (timelineData.maxTime - timelineData.minTime || 1) * 100
            const width = Math.max(0.5, endPos - startPos)
            const isSelected = ts.id === selectedTimeSliceId
            const colorClass = getTimeSliceColor(ts.kind)
            return (
              <Tooltip
                key={ts.id}
                content={
                  <div className="text-xs">
                    <div className="font-medium">{ts.kind || "timeslice"}</div>
                    <div className="text-zinc-400">{formatTimeLabel(ts.start ?? 0)} - {formatTimeLabel(ts.end ?? 0)}</div>
                  </div>
                }
                placement="top"
              >
                <button
                  onClick={() => onSelectTimeSlice?.(ts)}
                  className={`absolute top-1/2 -translate-y-1/2 h-4 rounded transition-all ${colorClass} ${
                    isSelected ? "ring-1 ring-white/50 z-5" : "hover:brightness-125"
                  }`}
                  style={{ left: `${startPos}%`, width: `${width}%` }}
                />
              </Tooltip>
            )
          })}
          
          {/* Event markers */}
          {timelineData.events.slice(0, 100).map(event => {
            const pos = ((event.time ?? 0) - timelineData.minTime) / (timelineData.maxTime - timelineData.minTime || 1) * 100
            const isSelected = event.id === selectedNodeId
            return (
              <button
                key={event.id}
                title={event.label}
                onClick={() => onSelectNode(event.id)}
                className={`absolute top-1/2 -translate-y-1/2 -translate-x-1/2 transition-all ${
                  isSelected
                    ? "w-3 h-3 bg-cyan-400 rounded-full shadow-lg shadow-cyan-400/50 z-10"
                    : "w-1.5 h-1.5 bg-white/40 rounded-full hover:bg-white/80 hover:scale-150"
                }`}
                style={{ left: `${pos}%` }}
              />
            )
          })}

          {/* Selected indicator */}
          {selectedPosition !== null && (
            <div
              className="absolute top-0 bottom-0 w-0.5 bg-white/30 -translate-x-1/2"
              style={{ left: `${selectedPosition}%` }}
            />
          )}

          {/* Time labels */}
          <div className="absolute -bottom-4 left-0 text-[9px] font-mono text-zinc-600">
            {formatTimeLabel(timelineData.minTime)}
          </div>
          <div className="absolute -bottom-4 right-0 text-[9px] font-mono text-zinc-600">
            {formatTimeLabel(timelineData.maxTime)}
          </div>
        </div>

        {/* Quick questions */}
        <div className="flex items-center gap-1">
          {QUICK_QUESTIONS.map(q => (
            <Button
              key={q.id}
              size="sm"
              isIconOnly
              title={getQuickQuestionTooltip(q.id)}
              className="btn-glass min-w-8 w-8 h-8 text-sm"
              isLoading={isQuickRunning && quickAnswer?.id === q.id}
              onPress={() => onQuickQuestion(q.id)}
            >
              {q.icon}
            </Button>
          ))}
        </div>

        {/* Search */}
        <div className="relative">
          {searchExpanded ? (
            <div className="flex items-center gap-2">
              <Input
                size="sm"
                placeholder="语义搜索..."
                aria-label="搜索查询"
                value={searchQuery}
                onChange={e => setSearchQuery(e.target.value)}
                onKeyDown={handleKeyDown}
                autoFocus
                classNames={{
                  base: "w-48",
                  input: "text-xs",
                  inputWrapper: "bg-white/5 border border-white/10 h-8"
                }}
              />
              <Button
                size="sm"
                className="btn-accent h-8 px-3 text-xs"
                isLoading={isSearching}
                onPress={handleSearch}
              >
                搜索
              </Button>
              <button
                onClick={() => setSearchExpanded(false)}
                className="text-zinc-500 hover:text-white p-1"
              >
                <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            </div>
          ) : (
            <button
              title="搜索 (⌘K)"
              onClick={() => setSearchExpanded(true)}
              className="btn-glass w-8 h-8 rounded-lg flex items-center justify-center text-zinc-400 hover:text-white"
            >
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
              </svg>
            </button>
          )}
        </div>

        {/* Search results preview */}
        {searchResults.length > 0 && (
          <div className="relative">
            <button
              title="查看搜索结果"
              className="px-2.5 py-1 rounded-full text-[10px] font-medium bg-cyan-500/10 border border-cyan-500/30 text-cyan-400 hover:bg-cyan-500/20 transition-colors"
              onClick={() => setShowSearchResults(!showSearchResults)}
            >
              🔍 {searchResults.length} 命中
            </button>
            
            {/* Search results dropdown */}
            {showSearchResults && (
              <div className="absolute bottom-full right-0 mb-2 w-72 max-h-64 overflow-y-auto rounded-lg bg-zinc-900/95 border border-white/10 shadow-xl backdrop-blur-md">
                <div className="sticky top-0 flex items-center justify-between px-3 py-2 bg-zinc-900/95 border-b border-white/10">
                  <span className="text-[10px] uppercase tracking-wider text-zinc-500">搜索结果</span>
                  <button
                    onClick={() => setShowSearchResults(false)}
                    className="text-zinc-500 hover:text-white"
                  >
                    <svg className="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                    </svg>
                  </button>
                </div>
                <div className="p-2 space-y-1">
                  {searchResults.slice(0, 10).map((hit, idx) => {
                    const targetId = resolveHitTarget(hit)
                    const content = hit.entry?.contents?.[0] || hit.id
                    const isSelected = targetId === selectedNodeId
                    return (
                      <button
                        key={hit.id || idx}
                        onClick={() => {
                          if (targetId) {
                            onSelectNode(targetId)
                            setShowSearchResults(false)
                          }
                        }}
                        className={`w-full text-left px-2 py-1.5 rounded text-xs transition-colors ${
                          isSelected
                            ? "bg-cyan-500/20 text-cyan-300"
                            : "hover:bg-white/5 text-zinc-300"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate flex-1">{typeof content === "string" ? content.slice(0, 50) : hit.id}</span>
                          <span className="text-[9px] font-mono text-zinc-500 shrink-0">
                            {hit.score.toFixed(2)}
                          </span>
                        </div>
                      </button>
                    )
                  })}
                  {searchResults.length > 10 && (
                    <div className="text-center text-[10px] text-zinc-500 py-1">
                      +{searchResults.length - 10} 更多
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        )}

        {/* Quick answer preview */}
        {quickAnswer && quickAnswer.items.length > 0 && (
          <button
            title={quickAnswer.summary || "查看结果"}
            className="px-2.5 py-1 rounded-full text-[10px] font-medium bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 hover:bg-emerald-500/20 transition-colors"
            onClick={() => {
              const firstItem = quickAnswer.items[0]
              if (firstItem?.targetId) {
                onSelectNode(firstItem.targetId)
              }
            }}
          >
            ✓ {quickAnswer.items.length} 结果
          </button>
        )}
      </div>
    </footer>
  )
}

function formatTimeLabel(seconds: number): string {
  if (seconds < 60) return `${seconds.toFixed(0)}s`
  const mins = Math.floor(seconds / 60)
  const secs = Math.floor(seconds % 60)
  return `${mins}:${secs.toString().padStart(2, "0")}`
}

function getQuickQuestionTooltip(id: string): string {
  switch (id) {
    case "speech_ai": return "我提到「人工智能」是在什么时候？"
    case "object_red_cup": return "画面里出现过红色的杯子吗？"
    case "arrive_home": return "我回家后做的第一件事是什么？"
    case "use_phone": return "我昨天玩手机玩了多久？"
    default: return ""
  }
}

function getTimeSliceColor(kind?: string): string {
  switch (kind) {
    case "media_day":
      return "bg-violet-500/20"
    case "media_hour":
      return "bg-cyan-500/20"
    case "media_window":
      return "bg-emerald-500/20"
    case "dialog_session":
      return "bg-amber-500/20"
    default:
      return "bg-zinc-500/20"
  }
}
