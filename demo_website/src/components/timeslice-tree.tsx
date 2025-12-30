import { useState, useCallback } from "react"
import { Button, Chip, Spinner } from "@nextui-org/react"
import { TimeSlice, TimeSliceEvent } from "../lib/types"
import { fetchTimeSliceTree, fetchTimeSliceChildren, fetchTimeSliceEvents } from "../lib/api"

interface TimeSliceTreeProps {
  sourceId?: string
  onSelectTimeSlice?: (ts: TimeSlice) => void
  onSelectEvent?: (event: TimeSliceEvent) => void
  onSeek?: (time: number) => void
}

interface TreeNode extends TimeSlice {
  children?: TreeNode[]
  events?: TimeSliceEvent[]
  isLoading?: boolean
  isExpanded?: boolean
  isEventsExpanded?: boolean
  isEventsLoading?: boolean
}

export function TimeSliceTree({ sourceId, onSelectTimeSlice, onSelectEvent, onSeek }: TimeSliceTreeProps) {
  const [rootNodes, setRootNodes] = useState<TreeNode[]>([])
  const [isLoadingRoot, setIsLoadingRoot] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const loadRootNodes = useCallback(async () => {
    setIsLoadingRoot(true)
    setError(null)
    try {
      const items = await fetchTimeSliceTree({ rootKind: "media_day", sourceId, limit: 50 })
      setRootNodes(items.map(ts => ({ ...ts, isExpanded: false, isEventsExpanded: false })))
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load TimeSlice tree")
    } finally {
      setIsLoadingRoot(false)
    }
  }, [sourceId])

  const loadChildren = useCallback(async (nodeId: string) => {
    setRootNodes(prev => updateNode(prev, nodeId, { isLoading: true }))
    try {
      const children = await fetchTimeSliceChildren({ timesliceId: nodeId, limit: 100 })
      setRootNodes(prev => updateNode(prev, nodeId, {
        children: children.map(ts => ({ ...ts, isExpanded: false, isEventsExpanded: false })),
        isLoading: false,
        isExpanded: true
      }))
    } catch {
      setRootNodes(prev => updateNode(prev, nodeId, { isLoading: false }))
    }
  }, [])

  const loadEvents = useCallback(async (nodeId: string) => {
    setRootNodes(prev => updateNode(prev, nodeId, { isEventsLoading: true }))
    try {
      const events = await fetchTimeSliceEvents({ timesliceId: nodeId, limit: 100 })
      setRootNodes(prev => updateNode(prev, nodeId, {
        events,
        isEventsLoading: false,
        isEventsExpanded: true
      }))
    } catch {
      setRootNodes(prev => updateNode(prev, nodeId, { isEventsLoading: false }))
    }
  }, [])

  const toggleExpand = useCallback((nodeId: string, hasChildren: boolean) => {
    setRootNodes(prev => {
      const node = findNode(prev, nodeId)
      if (!node) return prev
      if (node.isExpanded) {
        // Collapse
        return updateNode(prev, nodeId, { isExpanded: false })
      }
      // Expand - load children if needed
      if (hasChildren && (!node.children || node.children.length === 0)) {
        loadChildren(nodeId)
        return prev
      }
      return updateNode(prev, nodeId, { isExpanded: true })
    })
  }, [loadChildren])

  const toggleEvents = useCallback((nodeId: string, hasEvents: boolean) => {
    setRootNodes(prev => {
      const node = findNode(prev, nodeId)
      if (!node) return prev
      if (node.isEventsExpanded) {
        return updateNode(prev, nodeId, { isEventsExpanded: false })
      }
      if (hasEvents && (!node.events || node.events.length === 0)) {
        loadEvents(nodeId)
        return prev
      }
      return updateNode(prev, nodeId, { isEventsExpanded: true })
    })
  }, [loadEvents])

  const handleSeek = useCallback((time: number | null) => {
    if (time !== null && onSeek) {
      onSeek(time)
    }
  }, [onSeek])

  return (
    <div className="h-full flex flex-col">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-white/5">
        <h3 className="text-sm font-semibold text-white flex items-center gap-2">
          <svg className="w-4 h-4 text-violet-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />
          </svg>
          时间片层级
        </h3>
        <Button
          size="sm"
          className="btn-glass text-xs"
          isLoading={isLoadingRoot}
          onPress={loadRootNodes}
        >
          {rootNodes.length > 0 ? "刷新" : "加载"}
        </Button>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto p-2">
        {error && (
          <div className="rounded-lg bg-rose-500/10 border border-rose-500/30 px-3 py-2 mb-2">
            <p className="text-xs text-rose-300">{error}</p>
          </div>
        )}

        {isLoadingRoot && rootNodes.length === 0 && (
          <div className="flex items-center justify-center py-8">
            <Spinner size="sm" color="secondary" />
          </div>
        )}

        {rootNodes.length === 0 && !isLoadingRoot && !error && (
          <div className="text-center text-zinc-500 text-xs py-8">
            点击"加载"查看时间片树
          </div>
        )}

        {rootNodes.length > 0 && (
          <div className="space-y-1">
            {rootNodes.map(node => (
              <TreeNodeItem
                key={node.id}
                node={node}
                depth={0}
                onToggleExpand={toggleExpand}
                onToggleEvents={toggleEvents}
                onSelectTimeSlice={onSelectTimeSlice}
                onSelectEvent={onSelectEvent}
                onSeek={handleSeek}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

interface TreeNodeItemProps {
  node: TreeNode
  depth: number
  onToggleExpand: (nodeId: string, hasChildren: boolean) => void
  onToggleEvents: (nodeId: string, hasEvents: boolean) => void
  onSelectTimeSlice?: (ts: TimeSlice) => void
  onSelectEvent?: (event: TimeSliceEvent) => void
  onSeek: (time: number | null) => void
}

function TreeNodeItem({
  node,
  depth,
  onToggleExpand,
  onToggleEvents,
  onSelectTimeSlice,
  onSelectEvent,
  onSeek
}: TreeNodeItemProps) {
  const hasChildren = (node.childCount ?? 0) > 0
  const hasEvents = (node.eventCount ?? 0) > 0
  const indent = depth * 16

  const kindColors: Record<string, string> = {
    media_day: "bg-violet-500/20 text-violet-300",
    media_hour: "bg-cyan-500/20 text-cyan-300",
    media_window: "bg-emerald-500/20 text-emerald-300",
    dialog_session: "bg-amber-500/20 text-amber-300"
  }

  const kindLabel = node.kind || "unknown"
  const colorClass = kindColors[kindLabel] || "bg-zinc-500/20 text-zinc-300"

  const timeRange = formatTimeRange(node.start, node.end)

  return (
    <div>
      {/* Node row */}
      <div
        className="group flex items-center gap-2 px-2 py-1.5 rounded-lg hover:bg-white/5 cursor-pointer transition-colors"
        style={{ paddingLeft: `${8 + indent}px` }}
        onClick={() => onSelectTimeSlice?.(node)}
      >
        {/* Expand/Collapse toggle */}
        {hasChildren ? (
          <button
            className="w-4 h-4 flex items-center justify-center text-zinc-400 hover:text-white"
            onClick={(e) => {
              e.stopPropagation()
              onToggleExpand(node.id, hasChildren)
            }}
          >
            {node.isLoading ? (
              <Spinner size="sm" color="default" />
            ) : (
              <svg
                className={`w-3 h-3 transition-transform ${node.isExpanded ? "rotate-90" : ""}`}
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
              </svg>
            )}
          </button>
        ) : (
          <span className="w-4" />
        )}

        {/* Kind chip */}
        <Chip size="sm" classNames={{ base: `${colorClass} h-5`, content: "text-[10px] px-1" }}>
          {kindLabel.replace("media_", "").replace("_", " ")}
        </Chip>

        {/* Time range */}
        <span className="text-xs text-zinc-400 font-mono flex-1 truncate">
          {timeRange}
        </span>

        {/* Counts */}
        <div className="flex items-center gap-2 text-[10px]">
          {hasChildren && (
            <span className="text-zinc-500" title="子时间片数量">
              {node.childCount}
              <svg className="w-3 h-3 inline ml-0.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 6h16M4 12h16M4 18h16" />
              </svg>
            </span>
          )}
          {hasEvents && (
            <button
              className="text-cyan-400 hover:text-cyan-300 flex items-center gap-0.5"
              title="查看事件"
              onClick={(e) => {
                e.stopPropagation()
                onToggleEvents(node.id, hasEvents)
              }}
            >
              {node.isEventsLoading ? (
                <Spinner size="sm" color="secondary" />
              ) : (
                <>
                  {node.eventCount}
                  <svg className="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 10V3L4 14h7v7l9-11h-7z" />
                  </svg>
                </>
              )}
            </button>
          )}
        </div>

        {/* Seek button */}
        {node.start !== null && (
          <button
            className="opacity-0 group-hover:opacity-100 text-zinc-400 hover:text-white transition-opacity"
            title="跳转到此时间"
            onClick={(e) => {
              e.stopPropagation()
              onSeek(node.start)
            }}
          >
            <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M14.752 11.168l-3.197-2.132A1 1 0 0010 9.87v4.263a1 1 0 001.555.832l3.197-2.132a1 1 0 000-1.664z" />
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
          </button>
        )}
      </div>

      {/* Events list (collapsible) */}
      {node.isEventsExpanded && node.events && node.events.length > 0 && (
        <div className="ml-6 pl-2 border-l border-white/10 space-y-1 my-1" style={{ marginLeft: `${24 + indent}px` }}>
          {node.events.map(ev => (
            <div
              key={ev.id}
              className="group flex items-center gap-2 px-2 py-1 rounded hover:bg-white/5 cursor-pointer text-xs"
              onClick={() => onSelectEvent?.(ev)}
            >
              <svg className="w-3 h-3 text-cyan-400 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 10V3L4 14h7v7l9-11h-7z" />
              </svg>
              <span className="text-zinc-300 truncate flex-1">
                {ev.summary || ev.eventType || "Event"}
              </span>
              {ev.eventType && (
                <Chip size="sm" classNames={{ base: "bg-zinc-500/20 h-4", content: "text-[9px] text-zinc-400 px-1" }}>
                  {ev.eventType}
                </Chip>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Children (recursive) */}
      {node.isExpanded && node.children && node.children.length > 0 && (
        <div className="border-l border-white/5" style={{ marginLeft: `${12 + indent}px` }}>
          {node.children.map(child => (
            <TreeNodeItem
              key={child.id}
              node={child}
              depth={depth + 1}
              onToggleExpand={onToggleExpand}
              onToggleEvents={onToggleEvents}
              onSelectTimeSlice={onSelectTimeSlice}
              onSelectEvent={onSelectEvent}
              onSeek={onSeek}
            />
          ))}
        </div>
      )}
    </div>
  )
}

// Helper functions

function formatTimeRange(start: number | null, end: number | null): string {
  if (start === null && end === null) return "—"
  const formatTime = (t: number) => {
    const hours = Math.floor(t / 3600)
    const mins = Math.floor((t % 3600) / 60)
    const secs = Math.floor(t % 60)
    if (hours > 0) {
      return `${hours}:${mins.toString().padStart(2, "0")}:${secs.toString().padStart(2, "0")}`
    }
    return `${mins}:${secs.toString().padStart(2, "0")}`
  }
  if (start !== null && end !== null) {
    return `${formatTime(start)} - ${formatTime(end)}`
  }
  if (start !== null) return `${formatTime(start)} -`
  return `- ${formatTime(end!)}`
}

function updateNode(nodes: TreeNode[], nodeId: string, updates: Partial<TreeNode>): TreeNode[] {
  return nodes.map(node => {
    if (node.id === nodeId) {
      return { ...node, ...updates }
    }
    if (node.children && node.children.length > 0) {
      return { ...node, children: updateNode(node.children, nodeId, updates) }
    }
    return node
  })
}

function findNode(nodes: TreeNode[], nodeId: string): TreeNode | null {
  for (const node of nodes) {
    if (node.id === nodeId) return node
    if (node.children && node.children.length > 0) {
      const found = findNode(node.children, nodeId)
      if (found) return found
    }
  }
  return null
}

