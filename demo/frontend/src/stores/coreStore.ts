import { create } from 'zustand'
import type { JobStatus } from '@/types'
import { apiService } from '@/services/api'

interface CoreState {
  currentJob: string | null
  jobStatus: JobStatus | null
  timeline: Record<string, any>
  executedSteps: string[]
  eventSource: EventSource | null

  actions: {
    startVideoProcessing: (videoUrl?: string, file?: File) => Promise<void>
    subscribeToJob: () => void
    unsubscribeFromJob: () => void
    reset: () => void
  }
}

export const useCoreStore = create<CoreState>((set, get) => ({
  currentJob: null,
  jobStatus: null,
  timeline: {},
  executedSteps: [],
  eventSource: null,

  actions: {
    async startVideoProcessing(videoUrl, file) {
      try {
        const { job_id } = file
          ? await apiService.uploadVideo(file)
          : await apiService.createVideoJob(videoUrl!)

        set({ currentJob: job_id })
      } catch (error) {
        console.error('创建任务失败:', error)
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
                    },
                  },
                  executedSteps: [...state.executedSteps, data.name],
                }
              })
              break

            case 'finished':
              console.log('任务完成')
              break

            case 'failed':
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
          console.error('SSE 连接错误:', error)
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

    reset() {
      get().actions.unsubscribeFromJob()
      set({
        currentJob: null,
        jobStatus: null,
        timeline: {},
        executedSteps: [],
      })
    },
  },
}))
