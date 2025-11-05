import { create } from 'zustand'
import type { PerformanceMetrics } from '@/types'

interface MemoryMetrics {
  pAt1: number
  pAt5: number
  rAt10: number
  mrr: number
  top1: number
  latency: number
  totalQueries: number
  successfulQueries: number
  avgPrecision: number
  avgRecall: number
}

interface MetricsState {
  performanceMetrics: PerformanceMetrics | null
  memoryMetrics: MemoryMetrics | null

  actions: {
    setMemoryMetrics: (metrics: MemoryMetrics) => void
  }
}

export const useMetricsStore = create<MetricsState>((set) => ({
  performanceMetrics: null,
  memoryMetrics: null,

  actions: {
    setMemoryMetrics(metrics) {
      set({ memoryMetrics: metrics })
    },
  },
}))
