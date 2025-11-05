import { create } from 'zustand'
import type { GraphData } from '@/types'
import { apiService } from '@/services/api'

interface GraphState {
  graphData: GraphData | null
  graphMode: 'interactive' | 'static'
  thumbnailUrl: string | null
  graphImageUrl: string | null

  actions: {
    loadGraphData: () => Promise<void>
    loadThumbnail: () => Promise<void>
    setGraphMode: (mode: 'interactive' | 'static') => void
  }
}

export const useGraphStore = create<GraphState>((set, get) => ({
  graphData: null,
  graphMode: 'interactive',
  thumbnailUrl: null,
  graphImageUrl: null,

  actions: {
    async loadGraphData() {
      const { currentJob } = useCoreStore.getState()
      if (!currentJob) return

      try {
        const data = await apiService.getGraphSnapshot(currentJob)
        set({ graphData: data })
      } catch (error) {
        console.error('加载图谱失败:', error)
      }
    },

    async loadThumbnail() {
      const { currentJob } = useCoreStore.getState()
      if (!currentJob) return

      try {
        const blob = await apiService.getThumbnail(currentJob)
        const url = URL.createObjectURL(blob)
        set({ thumbnailUrl: url })
      } catch (error) {
        console.error('加载缩略图失败:', error)
      }
    },

    setGraphMode(mode) {
      set({ graphMode: mode })
    },
  },
}))

import { useCoreStore } from './coreStore'
