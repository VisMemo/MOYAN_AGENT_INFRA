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
  jobActive: boolean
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
    saveCache: () => void
    restoreFromCache: () => void
    resetForNewJob: () => void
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
  jobActive: false,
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
    saveCache() {
      try {
        const { currentJob, graphData, jobStatus } = get()
        if (currentJob) localStorage.setItem('moyan.currentJob', currentJob)
        if (graphData) localStorage.setItem('moyan.graphData', JSON.stringify(graphData))
        if (jobStatus) localStorage.setItem('moyan.jobStatus', JSON.stringify(jobStatus))
      } catch (e) {
        // ignore storage errors
      }
    },

    async restoreFromCache() {
      try {
        const jobId = localStorage.getItem('moyan.currentJob')
        const graphStr = localStorage.getItem('moyan.graphData')
        const statusStr = localStorage.getItem('moyan.jobStatus')
        const graphData = graphStr ? JSON.parse(graphStr) : null
        const jobStatus = statusStr ? JSON.parse(statusStr) : null
        // 恢复缓存用于查看，不表示有活动任务
        set({ currentJob: jobId, graphData, jobStatus, jobActive: false, eventSource: null })

        // 若本地没有图谱缓存，则尝试从服务端缓存列表恢复（按视频名）
        if (!graphData) {
          const list = await apiService.listCachedJobs()
          const items = list?.items || []
          if (items.length === 0) {
            get().actions.addLog('未发现服务器缓存', 'error')
            return
          }
          let chosen = items[0]
          if (items.length > 1) {
            // 简易选择：弹窗列出视频名供选择
            const menu = items
              .map((it, idx) => `${idx + 1}. ${it.video_name}  (nodes:${it.nodes}, edges:${it.edges})`)
              .join('\n')
            // eslint-disable-next-line no-alert
            const input = window.prompt(`选择要恢复的缓存：\n${menu}\n输入序号`, '1')
            const idx = Math.max(1, Math.min(items.length, parseInt(String(input || '1'), 10) || 1)) - 1
            chosen = items[idx]
          }
          try {
            const id = chosen.job_id || ''
            if (id) {
              const data = await apiService.getGraphSnapshot(id)
              set({ currentJob: id, graphData: data })
              get().actions.saveCache()
              get().actions.addLog(`已从缓存恢复: ${chosen.video_name}`)
            } else {
              // 无 job_id 时，直接调用 cached_ctx 并从 snapshot 字段恢复
              const ctx = await apiService.getCachedCtx(chosen.video_name)
              const snap = ctx?.snapshot
              if (snap) {
                set({ currentJob: chosen.video_name, graphData: snap })
                get().actions.saveCache()
                get().actions.addLog(`已从缓存恢复: ${chosen.video_name}`)
              }
            }
          } catch {
            get().actions.addLog('从服务器缓存恢复失败', 'error')
          }
        }
      } catch (e) {
        // ignore parse errors
      }
    },
    resetForNewJob() {
      // 清理任务态，便于开始新任务；不强制清空 graphData，用户仍可查看缓存
      get().actions.unsubscribeFromJob()
      set({ currentJob: null, jobStatus: null, jobActive: false })
    },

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
              // 保存缓存（延时以等待 graph 加载）
              setTimeout(() => get().actions.saveCache(), 600)
              set({ jobActive: false })
              break

            case 'failed':
              get().actions.addLog(`任务失败: ${data.error}`, 'error')
              set((state) => ({
                jobStatus: {
                  ...state.jobStatus!,
                  status: 'failed',
                },
              }))
              set({ jobActive: false })
              break
          }
        },
        (error) => {
          get().actions.addLog(`SSE 连接错误: ${error}`, 'error')
        }
      )

      set({ eventSource, jobActive: true })
    },

    unsubscribeFromJob() {
      const { eventSource } = get()
      if (eventSource) {
        eventSource.close()
        set({ eventSource: null, jobActive: false })
      }
    },

    async loadGraphData() {
      const { currentJob } = get()
      if (!currentJob) return

      try {
        const data = await apiService.getGraphSnapshot(currentJob)
        set({ graphData: data })
        // cache snapshot
        get().actions.saveCache()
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
