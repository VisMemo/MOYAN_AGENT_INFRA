import { create } from 'zustand'
import type { JobStatus, LogEntry, TimelineStep, GraphData, ChatMessage, PerformanceMetrics } from '@/types'
import { apiService } from '@/services/api'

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

interface AppState {
  currentJob: string | null
  jobStatus: JobStatus | null
  logs: LogEntry[]
  timeline: Record<string, TimelineStep>
  executedSteps: string[]
  graphData: GraphData | null
  graphMode: 'interactive' | 'static'
  chatLog: ChatMessage[]
  thumbnailUrl: string | null
  graphImageUrl: string | null
  performanceMetrics: PerformanceMetrics | null
  memoryMetrics: MemoryMetrics | null
  eventSource: EventSource | null

  actions: {
    startVideoProcessing: (videoUrl?: string, file?: File) => Promise<void>
    subscribeToJob: () => void
    unsubscribeFromJob: () => void
    loadGraphData: () => Promise<void>
    loadThumbnail: () => Promise<void>
    sendChatMessage: (message: string) => Promise<void>
    setGraphMode: (mode: 'interactive' | 'static') => void
    clearLogs: () => void
    reset: () => void
    addLog: (message: string, type?: LogEntry['type']) => void
    setMemoryMetrics: (metrics: MemoryMetrics) => void
  }
}

export const useAppStore = create<AppState>((set, get) => ({
  currentJob: null,
  jobStatus: null,
  logs: [],
  timeline: {},
  executedSteps: [],
  graphData: null,
  graphMode: 'interactive',
  chatLog: [],
  thumbnailUrl: null,
  graphImageUrl: null,
  performanceMetrics: null,
  memoryMetrics: null,
  eventSource: null,

  actions: {
    async startVideoProcessing(videoUrl, file) {
      try {
        const { job_id } = file
          ? await apiService.uploadVideo(file)
          : await apiService.createVideoJob(videoUrl!)

        set({ currentJob: job_id })
        get().actions.addLog(`任务已创建: ${job_id}`)

        get().actions.subscribeToJob()
      } catch (error) {
        get().actions.addLog(`创建任务失败: ${error}`, 'error')
        throw error
      }
    },

    subscribeToJob() {
      const { currentJob } = get()
      if (!currentJob) return

      const eventSource = apiService.subscribeToSSE(
        currentJob,
        (event) => {
          const { event: eventType, data } = event

          switch (eventType) {
            case 'started':
              get().actions.addLog('任务已开始')
              break

            case 'progress':
              set((state) => ({
                jobStatus: {
                  ...state.jobStatus!,
                  progress: data.value,
                },
              }))
              break

            case 'step_start':
              set((state) => ({
                timeline: {
                  ...state.timeline,
                  [data.name]: {
                    name: data.name,
                    startedAt: Date.now(),
                  },
                },
                jobStatus: {
                  ...state.jobStatus!,
                  current_step: data.name,
                },
              }))
              get().actions.addLog(`开始: ${data.name}`)
              break

            case 'step_end':
              set((state) => {
                const step = state.timeline[data.name]
                return {
                  timeline: {
                    ...state.timeline,
                    [data.name]: {
                      ...step,
                      finishedAt: Date.now(),
                      duration: (Date.now() - (step?.startedAt || 0)) / 1000,
                      memoryDelta: data.memory_delta,
                      stepType: data.step_type,
                      details: data.details,
                    },
                  },
                  executedSteps: [...state.executedSteps, data.name],
                }
              })
              get().actions.addLog(`完成: ${data.name} (${data.elapsed_ms}ms)`)
              break

            case 'step_tick':
              get().actions.addLog(`步骤进度: ${data.name} (${data.elapsed_ms}ms)`)
              break

            case 'log':
              get().actions.addLog(data.message)
              break

            case 'finished':
              get().actions.addLog('任务已完成!', 'success')
              get().actions.loadGraphData()
              get().actions.loadThumbnail()
              break

            case 'failed':
              get().actions.addLog(`任务失败: ${data.error}`, 'error')
              set((state) => ({
                jobStatus: {
                  ...state.jobStatus!,
                  status: 'failed',
                },
              }))
              break
          }
        },
        (error) => {
          get().actions.addLog(`SSE 连接错误: ${error}`, 'error')
        }
      )

      set({ eventSource })
    },

    unsubscribeFromJob() {
      const { eventSource } = get()
      if (eventSource) {
        eventSource.close()
        set({ eventSource: null })
      }
    },

    async loadGraphData() {
      const { currentJob } = get()
      if (!currentJob) return

      try {
        const data = await apiService.getGraphSnapshot(currentJob)
        set({ graphData: data })
      } catch (error) {
        get().actions.addLog(`加载图谱失败: ${error}`, 'error')
      }
    },

    async loadThumbnail() {
      const { currentJob } = get()
      if (!currentJob) return

      try {
        const blob = await apiService.getThumbnail(currentJob)
        const url = URL.createObjectURL(blob)
        set({ thumbnailUrl: url })
      } catch (error) {
        console.error('Failed to load thumbnail:', error)
      }
    },

    async sendChatMessage(message: string) {
      const { currentJob, chatLog } = get()

      const userMessage: ChatMessage = {
        id: Date.now().toString(),
        type: 'user',
        content: message,
        timestamp: new Date(),
      }

      const assistantMessage: ChatMessage = {
        id: (Date.now() + 1).toString(),
        type: 'assistant',
        content: '',
        timestamp: new Date(),
        isLoading: true,
      }

      set({
        chatLog: [...chatLog, userMessage, assistantMessage],
      })

      try {
        await apiService.subscribeToChatStream(
          currentJob,
          message,
          (chunk) => {
            if (chunk.type === 'content') {
              set((state) => ({
                chatLog: state.chatLog.map((msg) =>
                  msg.id === assistantMessage.id
                    ? { ...msg, content: msg.content + chunk.content, isLoading: false }
                    : msg
                ),
              }))
            }
          },
          (error) => {
            get().actions.addLog(`聊天错误: ${error}`, 'error')
            set((state) => ({
              chatLog: state.chatLog.map((msg) =>
                msg.id === assistantMessage.id
                  ? { ...msg, content: '抱歉，发生错误', isLoading: false }
                  : msg
              ),
            }))
          }
        )
      } catch (error) {
        get().actions.addLog(`发送消息失败: ${error}`, 'error')
        set((state) => ({
          chatLog: state.chatLog.map((msg) =>
            msg.id === assistantMessage.id
              ? { ...msg, content: '抱歉，发生错误', isLoading: false }
              : msg
          ),
        }))
      }
    },

    setGraphMode(mode) {
      set({ graphMode: mode })
    },

    clearLogs() {
      set({ logs: [] })
    },

    reset() {
      get().actions.unsubscribeFromJob()
      set({
        currentJob: null,
        jobStatus: null,
        logs: [],
        timeline: {},
        executedSteps: [],
        graphData: null,
        thumbnailUrl: null,
        graphImageUrl: null,
        performanceMetrics: null,
        memoryMetrics: null,
      })
    },

    addLog(message, type) {
      set((state) => ({
        logs: [
          ...state.logs,
          {
            message,
            timestamp: new Date().toLocaleTimeString(),
            type: type || 'info',
          },
        ],
      }))
    },

    setMemoryMetrics(metrics) {
      set({ memoryMetrics: metrics })
    },
  },
}))
