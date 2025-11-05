import { create } from 'zustand'
import { apiService } from '@/services/api'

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

      try {
        const timeline = await apiService.getSemanticTimeline(jobId)
        set({ timeline, isLoading: false })
      } catch (error) {
        console.error('获取语义时序失败:', error)
        set({
          error: error instanceof Error ? error.message : '未知错误',
          isLoading: false,
          timeline: null
        })
      }
    },

    clearError() {
      set({ error: null })
    },
  },
}))
