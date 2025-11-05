import { useEffect, useMemo, useState } from 'react'
import { useSemanticStore } from '@/stores/semanticStore'
import { useAppStore } from '@/stores/appStore'
import { Clock, Play, Database } from 'lucide-react'

interface SemanticTimelineProps {
  jobId?: string | null
}

export function SemanticTimeline({ jobId }: SemanticTimelineProps = {}) {
  const { timeline, isLoading, error, actions } = useSemanticStore()
  const { graphData } = useAppStore()
  const [showAllEvents, setShowAllEvents] = useState(false)

  // 当有 jobId 且图谱数据已加载时，自动加载语义时序
  useEffect(() => {
    if (jobId && graphData) {
      actions.loadSemanticTimeline(jobId)
    }
  }, [jobId, graphData, actions])

  // Calculate values - Hooks MUST be called in the same order every render
  const displayEvents = timeline?.events.slice(0, 8) || []
  const allEvents = timeline?.events || []
  const hasExtraEvents = timeline ? timeline.events.length > 8 : false

  // useMemo must be called unconditionally at the top level
  const eventsToDisplay = useMemo(() => {
    if (!timeline) return []
    return showAllEvents ? allEvents : displayEvents
  }, [timeline, showAllEvents, allEvents, displayEvents])

  if (isLoading) {
    return (
      <div className="space-y-3 text-sm">
        <div className="flex justify-between items-center p-2 bg-slate-50 rounded animate-pulse">
          <span className="text-slate-600">加载中...</span>
        </div>
      </div>
    )
  }

  if (error) {
    return (
      <div className="space-y-3 text-sm">
        <div className="flex justify-between items-center p-2 bg-red-50 rounded">
          <span className="text-red-600">错误</span>
          <span className="font-medium text-red-900">{error}</span>
        </div>
      </div>
    )
  }

  if (!timeline && !jobId) {
    return (
      <div className="space-y-3 text-sm">
        <div className="flex justify-between items-center p-2 bg-slate-50 rounded">
          <span className="text-slate-600">请先上传视频</span>
        </div>
      </div>
    )
  }

  if (!timeline) {
    return (
      <div className="space-y-3 text-sm">
        <div className="flex justify-between items-center p-2 bg-slate-50 rounded">
          <span className="text-slate-600">等待视频处理...</span>
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-3 text-sm">
      <div className="bg-gradient-to-r from-purple-50 to-blue-50 rounded-lg p-3 border border-purple-100">
        <div className="flex items-center gap-2 mb-2">
          <Database className="h-4 w-4 text-purple-600" />
          <span className="font-medium text-slate-900">语义时序</span>
        </div>
        <div className="grid grid-cols-2 gap-2 text-xs">
          <div className="flex items-center gap-1 text-slate-600">
            <Clock className="h-3 w-3" />
            <span>{timeline.time_range}</span>
          </div>
          <div className="text-slate-600">
            <span className="font-medium text-slate-900">{timeline.total_clips}</span> clips
          </div>
        </div>
      </div>

      <div className="space-y-2 max-h-40 overflow-y-auto pr-1">
        {eventsToDisplay.map((event, index) => (
          <div
            key={event.id}
            className="p-2 bg-slate-50 rounded hover:bg-slate-100 transition-colors cursor-pointer border border-slate-200"
          >
            <div className="flex items-start gap-2">
              <div className="flex-shrink-0 w-6 h-6 bg-purple-100 rounded-full flex items-center justify-center text-xs font-medium text-purple-700">
                {index + 1}
              </div>
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-1 mb-1">
                  <Play className="h-3 w-3 text-slate-500" />
                  <span className="text-xs text-slate-500 font-mono">
                    {event.time_range}
                  </span>
                </div>
                <p className="text-xs text-slate-700 leading-relaxed">
                  {event.description}
                </p>
              </div>
            </div>
          </div>
        ))}
      </div>

      {hasExtraEvents && (
        <div className="flex justify-center">
          <button
            type="button"
            onClick={() => setShowAllEvents((prev) => !prev)}
            className="px-3 py-1.5 text-xs border border-slate-200 rounded-lg text-slate-600 hover:text-slate-900 hover:border-slate-300 transition-colors bg-white shadow-sm"
          >
            {showAllEvents ? '折叠事件列表' : `展开全部事件（+${timeline.events.length - 8}）`}
          </button>
        </div>
      )}

      {timeline.statistics && (
        <div className="pt-2 border-t border-slate-200">
          <div className="grid grid-cols-3 gap-2 text-xs">
            <div className="text-center p-1 bg-slate-50 rounded">
              <div className="text-slate-500">节点</div>
              <div className="font-medium text-slate-900">
                {timeline.statistics.node_count}
              </div>
            </div>
            <div className="text-center p-1 bg-slate-50 rounded">
              <div className="text-slate-500">边</div>
              <div className="font-medium text-slate-900">
                {timeline.statistics.edge_count}
              </div>
            </div>
            <div className="text-center p-1 bg-slate-50 rounded">
              <div className="text-slate-500">段数</div>
              <div className="font-medium text-slate-900">
                {timeline.statistics.segment_count}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
