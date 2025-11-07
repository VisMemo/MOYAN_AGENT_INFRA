import { create } from 'zustand'
import { apiService } from '@/services/api'
import { useAppStore } from '@/stores/appStore'

interface SemanticEvent {
  id: string
  clip: number
  time_range: string
  description: string
}

interface SemanticTimeline {
  provider: string
  origin: string
  adapter: string
  segments: number
  duration: string
  time_range: string
  events: SemanticEvent[]
  total_clips: number
  statistics?: {
    node_count: number
    edge_count: number
    segment_count: number
    avg_clip_duration: number
  }
}

interface SemanticState {
  timeline: SemanticTimeline | null
  isLoading: boolean
  error: string | null

  actions: {
    loadSemanticTimeline: (jobId?: string) => Promise<void>
    clearError: () => void
  }
}

export const useSemanticStore = create<SemanticState>((set, get) => ({
  timeline: null,
  isLoading: false,
  error: null,

  actions: {
    async loadSemanticTimeline(jobId?: string) {
      set({ isLoading: true, error: null })

      // 尝试从本地缓存读取（加速恢复体验）
      try {
        const cached = localStorage.getItem('moyan.timeline')
        if (cached) {
          const tl = JSON.parse(cached)
          if (tl && typeof tl === 'object' && tl.events) {
            set({ timeline: tl })
          }
        }
      } catch {}

      try {
        const timeline = await apiService.getSemanticTimeline(jobId)
        set({ timeline, isLoading: false })
        try { localStorage.setItem('moyan.timeline', JSON.stringify(timeline)) } catch {}
      } catch (error) {
        // 后端不可用或 job_id 不存在时，基于当前图谱在前端构建一个最小时序作为兜底
        try {
          const { graphData } = useAppStore.getState()
          if (graphData && Array.isArray(graphData.nodes)) {
            const fallback = buildTimelineFromGraph(graphData)
            set({ timeline: fallback, isLoading: false, error: null })
            try { localStorage.setItem('moyan.timeline', JSON.stringify(fallback)) } catch {}
            return
          }
        } catch {}
        console.error('获取语义时序失败:', error)
        set({ error: '语义时序不可用', isLoading: false, timeline: null })
      }
    },

    clearError() {
      set({ error: null })
    },
  },
}))

// 最小前端构建：从 graphData 构造兜底语义时序
function buildTimelineFromGraph(graphData: any) {
  const nodes = graphData?.nodes || []
  const edges = graphData?.edges || []
  // 分组：clip_id → 节点
  const byClip: Record<number, any[]> = {}
  for (const n of nodes) {
    const cid = typeof n.clip_id === 'number' ? n.clip_id : (typeof n.clip_id === 'string' ? parseInt(n.clip_id, 10) : 0)
    const key = Number.isFinite(cid) ? cid : 0
    if (!byClip[key]) byClip[key] = []
    byClip[key].push(n)
  }
  const clipIds = Object.keys(byClip).map((k) => parseInt(k, 10)).sort((a, b) => a - b)
  const avgDur = 20
  const events: any[] = []
  for (const cid of clipIds.slice(0, 100)) {
    const clipNodes = byClip[cid] || []
    const start = (cid) * avgDur
    const end = (cid + 1) * avgDur
    // 简易描述：取前几个 label/type 组合
    const labels: string[] = []
    for (const n of clipNodes.slice(0, 6)) {
      if (n.label) labels.push(String(n.label))
      else if (n.type) labels.push(String(n.type))
    }
    const desc = labels.length ? labels.join('，') : `clip=${cid}`
    events.push({ id: String(events.length + 1).padStart(2, '0'), clip: cid, time_range: `[${start.toFixed(2)}–${end.toFixed(2)}s]`, description: desc })
  }
  return {
    provider: 'VisMemo',
    origin: 'Video Analysis',
    adapter: 'Client Fallback',
    segments: events.length,
    duration: `${(events.length * avgDur).toFixed(2)}s`,
    time_range: events.length ? `0.00s → ${(events.length * avgDur).toFixed(2)}s` : '0.00s → 0.00s',
    events,
    total_clips: events.length,
    statistics: {
      node_count: nodes.length,
      edge_count: edges.length,
      segment_count: events.length,
      avg_clip_duration: avgDur,
    },
  }
}
